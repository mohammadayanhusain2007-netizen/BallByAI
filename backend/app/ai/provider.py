import asyncio
import hashlib
import time
from typing import Any, Protocol

import httpx

from app.config import settings


def fallback_commentary(ball: dict) -> str:
    if ball["is_wicket"]:
        return "A wicket falls as the bowler makes the breakthrough."
    if ball["is_six"]:
        return "Maximum! The batter launches it cleanly over the rope."
    if ball["is_four"]:
        return "Cracked to the boundary for four."
    if ball["is_wide"]:
        return "Wide called; an extra is added to the score."
    if ball["is_noball"]:
        return "No-ball! The fielding side is penalised and the batter remains."
    if ball["runs"] == 0:
        return "No run — a well-directed delivery."
    if ball["runs"] >= 2:
        return f"Placed into the gap for {ball['runs']} runs."
    return "A single is tapped and completed safely."


def moderate_text(text: str) -> bool:
    blocked = {"idiot", "stupid", "hate", "kill", "abuse"}
    lowered = text.lower()
    return not any(word in lowered for word in blocked)


class AIProviderError(Exception):
    def __init__(self, message: str, status_code: int = 503):
        super().__init__(message)
        self.status_code = status_code


class AIProvider(Protocol):
    async def generate(self, prompt: str) -> str: ...


_client = httpx.AsyncClient(
    timeout=httpx.Timeout(20.0, connect=5.0),
    limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
)
_cache: dict[str, tuple[float, str]] = {}
_inflight: dict[str, asyncio.Future[str]] = {}
_cache_lock = asyncio.Lock()


async def start_ai_client() -> None:
    global _client
    if _client.is_closed:
        _client = httpx.AsyncClient(
            timeout=httpx.Timeout(20.0, connect=5.0),
            limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
        )


class GeminiProvider:
    async def generate(self, prompt: str) -> str:
        if not settings.gemini_api_key:
            raise AIProviderError("Gemini is enabled but GEMINI_API_KEY is not configured.", 503)
        model = settings.ai_model.removeprefix("models/")
        response = None
        for attempt in range(3):
            try:
                response = await _client.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                    headers={"x-goog-api-key": settings.gemini_api_key},
                    json={
                        "system_instruction": {
                            "parts": [{
                                "text": (
                                    "You are a cricket analyst. Use only supplied match data. "
                                    "Do not invent players, scores, events, or statistics. "
                                    "State when information is unavailable."
                                )
                            }]
                        },
                        "contents": [{"role": "user", "parts": [{"text": prompt[:12000]}]}],
                        "generationConfig": {"temperature": 0.3, "maxOutputTokens": 512},
                    },
                )
            except httpx.TimeoutException as exc:
                if attempt < 2:
                    await asyncio.sleep(0.25 * (2**attempt))
                    continue
                raise AIProviderError("Gemini request timed out.", 504) from exc
            except httpx.NetworkError as exc:
                if attempt < 2:
                    await asyncio.sleep(0.25 * (2**attempt))
                    continue
                raise AIProviderError("Gemini is temporarily unreachable.", 503) from exc
            if response.status_code in {500, 502, 503, 504} and attempt < 2:
                await asyncio.sleep(0.25 * (2**attempt))
                continue
            break
        if response is None:
            raise AIProviderError("Gemini is temporarily unavailable.", 503)
        if response.status_code in {400, 401, 403}:
            raise AIProviderError("Gemini rejected the API key, model, or request configuration.", 502)
        if response.status_code == 429:
            raise AIProviderError("Gemini quota or rate limit reached; retry after the provider's reset.", 429)
        if response.status_code == 404:
            raise AIProviderError("The configured Gemini model is unavailable for generateContent; update AI_MODEL.", 503)
        if response.status_code in {500, 502, 503, 504}:
            raise AIProviderError("Gemini is temporarily unavailable.", 503)
        if response.is_error:
            raise AIProviderError(f"Gemini returned HTTP {response.status_code}.", 502)
        try:
            payload: dict[str, Any] = response.json()
            candidates = payload.get("candidates") or []
            parts = candidates[0]["content"]["parts"]
            text = "".join(part.get("text", "") for part in parts if isinstance(part, dict))
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise AIProviderError("Gemini returned an unsupported response.", 502) from exc
        if not isinstance(text, str) or not text.strip():
            raise AIProviderError("Gemini returned an empty response.", 502)
        return text.strip()


class OpenAICompatibleProvider:
    async def generate(self, prompt: str) -> str:
        raise AIProviderError(
            "The configured OpenAI-compatible provider is no longer enabled; configure Gemini.",
            503,
        )


def get_ai_provider() -> AIProvider | None:
    if not settings.ai_enabled:
        return None
    if settings.ai_provider.lower() == "gemini":
        return GeminiProvider()
    raise AIProviderError(f"Unsupported AI_PROVIDER value: {settings.ai_provider}", 503)


async def generate_ai(prompt: str) -> str:
    global _cache
    provider = get_ai_provider()
    if provider is None:
        raise AIProviderError("AI is disabled; any fallback response must be labelled rule-based.", 503)
    key = hashlib.sha256(f"{settings.ai_model}\0{prompt}".encode()).hexdigest()
    owner = False
    async with _cache_lock:
        now = time.monotonic()
        cached = _cache.get(key)
        if cached and cached[0] > now:
            return cached[1]
        future = _inflight.get(key)
        if future is None:
            future = asyncio.get_running_loop().create_future()
            _inflight[key] = future
            owner = True
    if not owner:
        return await future
    try:
        result = await provider.generate(prompt)
        async with _cache_lock:
            if len(_cache) >= 512:
                _cache = {item: value for item, value in _cache.items() if value[0] > time.monotonic()}
                while len(_cache) >= 512:
                    _cache.pop(next(iter(_cache)))
            _cache[key] = (time.monotonic() + 120, result)
            future.set_result(result)
        return result
    except BaseException as exc:
        async with _cache_lock:
            if not future.done():
                future.set_exception(exc)
                future.exception()
        raise
    finally:
        async with _cache_lock:
            _inflight.pop(key, None)


async def close_ai_client() -> None:
    if not _client.is_closed:
        await _client.aclose()
