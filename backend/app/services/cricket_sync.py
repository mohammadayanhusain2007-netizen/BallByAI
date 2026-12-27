import asyncio
import logging
import time
from datetime import datetime, timezone
from typing import Any
from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.config import settings
from app.cricket.provider import (
    CricketProviderError,
    CricketProviderRateLimitError,
    normalize_match,
    provider,
)
from app.websocket.manager import manager

logger = logging.getLogger(__name__)
POLL_LOCK = "ballbyai:cricket:poll-lock"


class CricketSync:
    def __init__(self) -> None:
        self.matches: dict[str, dict[str, Any]] = {}
        self.updated_at: datetime | None = None
        self._last_poll = 0.0
        self._lock = asyncio.Lock()
        self._task: asyncio.Task | None = None
        self._running = False

    async def refresh(self, force: bool = False) -> dict[str, Any]:
        async with self._lock:
            now = time.monotonic()
            interval = self.refresh_interval()
            if not force and self.updated_at and now - self._last_poll < interval:
                return self.snapshot()
            redis = None
            lock_acquired = True
            if settings.environment.lower() == "production":
                redis = Redis.from_url(settings.redis_url, decode_responses=True, socket_connect_timeout=2)
                try:
                    lock_acquired = await redis.set(POLL_LOCK, "1", nx=True, ex=max(interval, 15))
                except RedisError as exc:
                    await redis.aclose()
                    raise CricketProviderError("Shared Cricket Data polling coordination is unavailable.", 503) from exc
                if not lock_acquired:
                    await redis.aclose()
                    return self.snapshot()
            try:
                rows = await provider.all_matches()
                normalized = {str(row.get("id", "")): normalize_match(row) for row in rows if row.get("id")}
                changed = []
                for match_id, row in normalized.items():
                    previous = self.matches.get(match_id)
                    if previous != row:
                        changed.append(row)
                self.matches = normalized
                self.updated_at = datetime.now(timezone.utc)
                self._last_poll = time.monotonic()
                for row in changed:
                    await manager.broadcast_ball(
                        f"cricket:{row['id']}",
                        {"type": "provider_match", "match": row, "updatedAt": self.updated_at.isoformat()},
                    )
                return self.snapshot()
            finally:
                if redis is not None:
                    await redis.delete(POLL_LOCK)
                    await redis.aclose()

    def refresh_interval(self) -> int:
        statuses = {row.get("status") for row in self.matches.values()}
        if "live" in statuses:
            return 15
        if "upcoming" in statuses:
            return 180
        return 600

    def snapshot(self) -> dict[str, Any]:
        return {
            "matches": list(self.matches.values()),
            "updatedAt": self.updated_at.isoformat() if self.updated_at else None,
            "source": "Cricket Data API",
        }

    def contains(self, match_id: str) -> bool:
        return match_id in self.matches

    async def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def _run(self) -> None:
        while self._running:
            sleep_for = self.refresh_interval()
            try:
                await self.refresh()
            except CricketProviderRateLimitError as exc:
                logger.warning("Cricket data sync paused after provider quota response")
                sleep_for = max(sleep_for, exc.retry_after)
            except CricketProviderError as exc:
                logger.warning("Cricket data sync unavailable: %s", str(exc))
            await asyncio.sleep(sleep_for)


cricket_sync = CricketSync()
