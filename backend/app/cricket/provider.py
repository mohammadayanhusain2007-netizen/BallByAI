import asyncio
import re
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Protocol
from urllib.parse import urljoin

import httpx

from app.config import settings


class CricketProviderError(Exception):
    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.status_code = status_code


class CricketProviderRateLimitError(CricketProviderError):
    def __init__(self, message: str, retry_after: int = 60):
        super().__init__(message, 429)
        self.retry_after = max(1, retry_after)


class CricketProvider(Protocol):
    async def all_matches(self) -> list[dict[str, Any]]: ...
    async def current_matches(self) -> list[dict[str, Any]]: ...
    async def match_info(self, match_id: str) -> dict[str, Any]: ...
    async def scorecard(self, match_id: str) -> dict[str, Any]: ...
    async def player_info(self, player_id: str) -> dict[str, Any]: ...
    async def close(self) -> None: ...


class CricketDataProvider:
    """Async, pooled adapter for Cricket Data's v1 API."""

    def __init__(self) -> None:
        self._client = httpx.AsyncClient(
            timeout=httpx.Timeout(8.0, connect=3.0),
            limits=httpx.Limits(max_connections=12, max_keepalive_connections=6),
        )
        self._cache: dict[str, tuple[float, Any]] = {}
        self._inflight: dict[str, asyncio.Future[dict[str, Any]]] = {}
        self._lock = asyncio.Lock()
        self._blocked_until = 0.0
        self._next_backoff = 60

    async def _get(self, endpoint: str, **params: str) -> dict[str, Any]:
        if not settings.cricket_data_api_key:
            raise CricketProviderError(
                "Cricket data provider is not configured. Set CRICKET_API_KEY.",
                503,
            )
        cache_key = f"{endpoint}:{sorted(params.items())}"
        owner = False
        async with self._lock:
            now = time.monotonic()
            cached = self._cache.get(cache_key)
            if cached and cached[0] > now:
                return cached[1]
            future = self._inflight.get(cache_key)
            if future is None:
                future = asyncio.get_running_loop().create_future()
                self._inflight[cache_key] = future
                owner = True
        if not owner:
            return await future

        try:
            payload = await self._request(endpoint, params)
            ttl = self._ttl(endpoint, payload)
            async with self._lock:
                if ttl:
                    now = time.monotonic()
                    if len(self._cache) >= 512:
                        self._cache = {
                            key: value for key, value in self._cache.items() if value[0] > now
                        }
                        while len(self._cache) >= 512:
                            self._cache.pop(next(iter(self._cache)))
                    self._cache[cache_key] = (now + ttl, payload)
                future.set_result(payload)
            return payload
        except BaseException as exc:
            async with self._lock:
                if not future.done():
                    future.set_exception(exc)
                    future.exception()
            raise
        finally:
            async with self._lock:
                self._inflight.pop(cache_key, None)

    async def _request(self, endpoint: str, params: dict[str, str]) -> dict[str, Any]:
        remaining = self._blocked_until - time.monotonic()
        if remaining > 0:
            raise CricketProviderRateLimitError(
                "Cricket data provider is temporarily blocked after a quota response.",
                retry_after=round(remaining),
            )
        if self._client.is_closed:
            self._client = httpx.AsyncClient(
                timeout=httpx.Timeout(8.0, connect=3.0),
                limits=httpx.Limits(max_connections=12, max_keepalive_connections=6),
            )
        url = urljoin(settings.cricket_data_base_url.rstrip("/") + "/", endpoint)
        for attempt in range(3):
            try:
                response = await self._client.get(
                    url,
                    params={"apikey": settings.cricket_data_api_key, **params},
                )
            except httpx.TimeoutException as exc:
                if attempt < 2:
                    await asyncio.sleep(0.25 * (2**attempt))
                    continue
                raise CricketProviderError("Cricket data provider request timed out.", 504) from exc
            except httpx.NetworkError as exc:
                if attempt < 2:
                    await asyncio.sleep(0.25 * (2**attempt))
                    continue
                raise CricketProviderError("Cricket data provider is temporarily unreachable.", 503) from exc

            if response.status_code in {502, 503, 504} and attempt < 2:
                await asyncio.sleep(0.25 * (2**attempt))
                continue
            if response.status_code in {401, 403}:
                raise CricketProviderError("Cricket data provider rejected the API key.", 502)
            if response.status_code == 429:
                retry_after = self._retry_after(
                    response.headers.get("Retry-After"),
                    response.text,
                )
                self._set_rate_limit_cooldown(retry_after)
                raise CricketProviderRateLimitError(
                    "Cricket data provider quota or rate limit reached; no retry was attempted.",
                    retry_after=retry_after,
                )
            if response.is_error:
                raise CricketProviderError(
                    f"Cricket data provider returned HTTP {response.status_code}.",
                    502,
                )
            try:
                payload = response.json()
            except ValueError as exc:
                raise CricketProviderError("Cricket data provider returned invalid JSON.", 502) from exc
            if not isinstance(payload, dict) or payload.get("status") not in {"success", "ok", True}:
                message = payload.get("reason") or payload.get("message") if isinstance(payload, dict) else None
                clean_message = str(message or "Cricket data provider rejected the request.")
                if settings.cricket_data_api_key:
                    clean_message = clean_message.replace(settings.cricket_data_api_key, "[redacted]")
                if "limit" in clean_message.lower() or "quota" in clean_message.lower():
                    retry_after = self._retry_after(None, clean_message)
                    self._set_rate_limit_cooldown(retry_after)
                    raise CricketProviderRateLimitError(clean_message, retry_after=retry_after)
                raise CricketProviderError(clean_message, 502)
            self._next_backoff = 60
            return payload
        raise CricketProviderError("Cricket data provider is temporarily unavailable.", 503)

    def _set_rate_limit_cooldown(self, seconds: int) -> None:
        self._blocked_until = max(self._blocked_until, time.monotonic() + seconds)
        self._next_backoff = min(max(self._next_backoff * 2, seconds), 3600)

    def _retry_after(self, header: str | None, message: str) -> int:
        if header:
            try:
                return min(max(int(float(header)), 1), 86400)
            except ValueError:
                try:
                    retry_at = parsedate_to_datetime(header)
                    if retry_at.tzinfo is None:
                        retry_at = retry_at.replace(tzinfo=timezone.utc)
                    return min(max(round((retry_at - datetime.now(timezone.utc)).total_seconds()), 1), 86400)
                except (TypeError, ValueError, OverflowError):
                    pass
        lowered_message = message.lower()
        if "hits today" in lowered_message and ("limit" in lowered_message or "exceed" in lowered_message):
            return 86400
        duration = re.search(r"\b(\d+)\s*(seconds?|minutes?|hours?)\b", message, re.IGNORECASE)
        if duration:
            amount = int(duration.group(1))
            unit = duration.group(2).lower()
            multiplier = 3600 if unit.startswith("hour") else 60 if unit.startswith("minute") else 1
            return min(max(amount * multiplier, 1), 86400)
        return self._next_backoff

    @staticmethod
    def _ttl(endpoint: str, payload: dict[str, Any]) -> int:
        configured = max(settings.cricket_data_cache_seconds, 0)
        if endpoint in {"currentMatches", "matches"}:
            matches = payload.get("data")
            statuses = {
                normalize_match(item)["status"]
                for item in matches
                if isinstance(item, dict)
            } if isinstance(matches, list) else set()
            if "live" in statuses:
                return min(configured or 15, 15)
            if "upcoming" in statuses:
                return max(configured, 180)
            return max(configured, 300)
        data = payload.get("data")
        status = str(data.get("status", "")).lower() if isinstance(data, dict) else ""
        if any(term in status for term in ("live", "in progress", "innings")):
            return min(configured or 15, 15)
        if any(term in status for term in ("complete", "result", "won", "abandon")):
            return max(configured, 300)
        return max(configured, 60)

    async def _match_list(self, endpoint: str) -> list[dict[str, Any]]:
        payload = await self._get(endpoint, offset="0")
        matches = payload.get("data")
        if not isinstance(matches, list):
            raise CricketProviderError("Cricket data provider response is missing its match list.")
        return [item for item in matches if isinstance(item, dict)]

    async def all_matches(self) -> list[dict[str, Any]]:
        return await self._match_list("matches")

    async def current_matches(self) -> list[dict[str, Any]]:
        return await self._match_list("currentMatches")

    async def match_info(self, match_id: str) -> dict[str, Any]:
        payload = await self._get("match_info", id=match_id)
        data = payload.get("data")
        if not isinstance(data, dict):
            raise CricketProviderError("Cricket data provider response is missing match details.")
        return data

    async def scorecard(self, match_id: str) -> dict[str, Any]:
        payload = await self._get("match_scorecard", id=match_id)
        data = payload.get("data")
        if not isinstance(data, dict):
            raise CricketProviderError("Cricket data provider response is missing scorecard details.")
        return data

    async def player_info(self, player_id: str) -> dict[str, Any]:
        payload = await self._get("player_info", id=player_id)
        data = payload.get("data")
        if not isinstance(data, dict):
            raise CricketProviderError("Cricket data provider response is missing player details.")
        return data

    async def close(self) -> None:
        if not self._client.is_closed:
            await self._client.aclose()


provider: CricketProvider = CricketDataProvider()


def normalize_match(data: dict[str, Any]) -> dict[str, Any]:
    teams = data.get("teams")
    if not isinstance(teams, list):
        teams = []
    status_text = str(data.get("status", "")).lower()
    if data.get("matchEnded") or any(word in status_text for word in ("won", "complete", "result", "abandon")):
        status = "completed"
    elif data.get("matchStarted") or any(word in status_text for word in ("live", "in progress", "innings")):
        status = "live"
    else:
        status = "upcoming"
    return {
        "id": str(data.get("id", "")),
        "title": str(data.get("name") or data.get("title") or "Match"),
        "teams": [str(team) for team in teams],
        "format": data.get("matchType"),
        "status": status,
        "statusText": data.get("status"),
        "venue": data.get("venue"),
        "date": data.get("dateTimeGMT") or data.get("date"),
        "scores": data.get("score") if isinstance(data.get("score"), list) else [],
        "source": "Cricket Data API",
        "isDemo": False,
    }
