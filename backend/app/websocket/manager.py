import asyncio
import json
import logging
from collections import defaultdict
from fastapi import WebSocket, WebSocketDisconnect
from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Ball, ChatMessage, User

logger = logging.getLogger(__name__)
PUBSUB_CHANNEL = "ballbyai:websocket:broadcast"


class ConnectionManager:
    def __init__(self):
        self.connections: dict[str, set[WebSocket]] = defaultdict(set)
        self.last_sequences: dict[WebSocket, int] = {}
        self.lock = asyncio.Lock()
        self._redis: Redis | None = None
        self._pubsub = None
        self._listener: asyncio.Task | None = None
        self.shared_pubsub_connected = False

    async def start_shared(self, redis_url: str) -> None:
        if self._listener and not self._listener.done():
            return
        redis = Redis.from_url(redis_url, decode_responses=True, socket_connect_timeout=2)
        try:
            await redis.ping()
            pubsub = redis.pubsub()
            await pubsub.subscribe(PUBSUB_CHANNEL)
        except RedisError as exc:
            await redis.aclose()
            raise RuntimeError("Redis WebSocket Pub/Sub could not be initialized.") from exc
        self._redis = redis
        self._pubsub = pubsub
        self.shared_pubsub_connected = True
        self._listener = asyncio.create_task(self._listen_shared())

    async def stop_shared(self) -> None:
        self.shared_pubsub_connected = False
        if self._listener:
            self._listener.cancel()
            try:
                await self._listener
            except asyncio.CancelledError:
                pass
            self._listener = None
        if self._pubsub:
            await self._pubsub.aclose()
            self._pubsub = None
        if self._redis:
            await self._redis.aclose()
            self._redis = None

    async def _listen_shared(self) -> None:
        if self._pubsub is None:
            self.shared_pubsub_connected = False
            return
        try:
            async for message in self._pubsub.listen():
                if message.get("type") != "message":
                    continue
                try:
                    envelope = json.loads(message["data"])
                    await self._broadcast_local(envelope["channel"], envelope["payload"])
                except (KeyError, TypeError, ValueError):
                    logger.error("Discarding malformed WebSocket Pub/Sub message")
        except asyncio.CancelledError:
            raise
        except RedisError:
            logger.exception("Redis WebSocket Pub/Sub listener failed")
        finally:
            self.shared_pubsub_connected = False

    async def connect_and_replay(self, match_id: str, since: int, websocket: WebSocket, db: AsyncSession):
        async with self.lock:
            await websocket.accept()
            self.connections[match_id].add(websocket)
            self.last_sequences[websocket] = since
            balls = (await db.execute(
                select(Ball).where(Ball.match_id == match_id, Ball.seq > since).order_by(Ball.seq.asc())
            )).scalars().all()
            for ball in balls:
                await websocket.send_json({"type": "ball", "seq": ball.seq, "data": self.ball_payload(ball)})
                self.last_sequences[websocket] = ball.seq
            messages = (await db.execute(
                select(ChatMessage, User.name)
                .join(User, ChatMessage.user_id == User.id)
                .where(ChatMessage.match_id == match_id)
                .order_by(ChatMessage.id.desc())
                .limit(50)
            )).all()
            for message, name in reversed(messages):
                await websocket.send_json({
                    "type": "chat",
                    "message": {
                        "id": message.id,
                        "name": name,
                        "text": message.text,
                        "timestamp": message.timestamp.isoformat(),
                    },
                })

    async def connect(self, channel: str, websocket: WebSocket):
        async with self.lock:
            await websocket.accept()
            self.connections[channel].add(websocket)
            self.last_sequences[websocket] = 0

    def disconnect(self, match_id: str, websocket: WebSocket):
        self.connections[match_id].discard(websocket)
        self.last_sequences.pop(websocket, None)

    async def broadcast_ball(self, match_id: str, payload: dict):
        if self._redis and self.shared_pubsub_connected:
            try:
                await self._redis.publish(
                    PUBSUB_CHANNEL,
                    json.dumps({"channel": match_id, "payload": payload}, separators=(",", ":")),
                )
                return
            except RedisError:
                self.shared_pubsub_connected = False
                logger.exception("Redis WebSocket broadcast failed; delivering only to local clients")
        elif self._redis:
            logger.error("Shared WebSocket Pub/Sub is unavailable; delivering only to local clients")
        await self._broadcast_local(match_id, payload)

    async def _broadcast_local(self, match_id: str, payload: dict) -> None:
        async with self.lock:
            stale = []
            seq = payload.get("seq")
            for websocket in list(self.connections[match_id]):
                try:
                    if isinstance(seq, int) and seq <= self.last_sequences.get(websocket, 0):
                        continue
                    await websocket.send_json(payload)
                    if isinstance(seq, int):
                        self.last_sequences[websocket] = seq
                except (RuntimeError, WebSocketDisconnect):
                    stale.append(websocket)
            for websocket in stale:
                self.disconnect(match_id, websocket)

    @staticmethod
    def ball_payload(ball: Ball):
        return {
            "innings": ball.innings, "over": ball.over, "ball": ball.ball,
            "runs": ball.runs, "extras": ball.extras, "isWide": ball.is_wide,
            "isNoball": ball.is_noball, "isWicket": ball.is_wicket,
            "batsman": ball.batsman, "bowler": ball.bowler,
            "text": ball.text, "commentary": ball.commentary,
        }


manager = ConnectionManager()
