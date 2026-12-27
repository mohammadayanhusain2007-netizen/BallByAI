import logging
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request
from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.config import settings

logger = logging.getLogger(__name__)
_redis: Redis | None = None
_memory: dict[str, deque[float]] = defaultdict(deque)


async def enforce_rate_limit(key: str, limit: int, window_seconds: int) -> None:
    global _redis
    if settings.environment.lower() == "production":
        try:
            if _redis is None:
                _redis = Redis.from_url(settings.redis_url, decode_responses=True, socket_connect_timeout=2)
            count = await _redis.incr(key)
            if count == 1:
                await _redis.expire(key, window_seconds)
            if count > limit:
                raise HTTPException(status_code=429, detail="Rate limit exceeded. Please try again later.")
            return
        except HTTPException:
            raise
        except RedisError as exc:
            logger.error("Shared rate-limit storage unavailable in production")
            raise HTTPException(status_code=503, detail="Rate limiting is unavailable; retry shortly.") from exc

    now = time.monotonic()
    events = _memory[key]
    while events and now - events[0] >= window_seconds:
        events.popleft()
    if len(events) >= limit:
        raise HTTPException(status_code=429, detail="Rate limit exceeded. Please try again later.")
    events.append(now)
    if len(_memory) > 10_000:
        expired = [item for item, timestamps in _memory.items() if not timestamps or now - timestamps[-1] >= window_seconds]
        for item in expired:
            _memory.pop(item, None)


def client_key(request: Request, scope: str) -> str:
    client = request.client.host if request.client else "unknown"
    return f"rate-limit:{scope}:{client}"


async def close_rate_limit_client() -> None:
    if _redis is not None:
        await _redis.aclose()
