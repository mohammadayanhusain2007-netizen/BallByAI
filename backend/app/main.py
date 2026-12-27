from contextlib import asynccontextmanager
import asyncio
import os
from pathlib import Path
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import settings
from app.database import engine, SessionLocal
from app.database import Base
from app.models import Match, Innings
from app.routers import auth, matches, predictions, chat, ask, admin, cricket
from app.ai.provider import close_ai_client, start_ai_client
from app.cricket.provider import CricketProviderError, provider as cricket_provider
from app.services.cricket_sync import cricket_sync
from app.simulator.demo import demo_simulator
from app.websocket.manager import manager
from app.services.rate_limit import close_rate_limit_client
from app.services.auth import SESSION_COOKIE_NAME


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        if settings.environment.lower() != "production":
            if settings.database_url.startswith("sqlite"):
                from alembic import command
                from alembic.config import Config

                backend_dir = Path(__file__).resolve().parents[1]
                alembic_config = Config(str(backend_dir / "alembic.ini"))
                alembic_config.set_main_option("prepend_sys_path", str(backend_dir))
                await asyncio.to_thread(command.upgrade, alembic_config, "head")
            async with engine.begin() as connection:
                await connection.run_sync(Base.metadata.create_all)
            await demo_simulator.ensure_match()
            await demo_simulator.start()
        else:
            await manager.start_shared(settings.redis_url)
        await start_ai_client()
        if settings.cricket_data_api_key and not os.getenv("PYTEST_CURRENT_TEST"):
            await cricket_sync.start()
        yield
    finally:
        await demo_simulator.stop()
        await cricket_sync.stop()
        await manager.stop_shared()
        await cricket_provider.close()
        await close_rate_limit_client()
        await close_ai_client()
        await engine.dispose()


app = FastAPI(
    title="BallByAI",
    description="Real-time cricket match centre",
    version="1.0.0",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in settings.cors_origins.split(",")],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def security_headers(request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Content-Security-Policy"] = settings.content_security_policy
    if settings.environment.lower() == "production":
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


@app.middleware("http")
async def protect_cookie_authenticated_mutations(request: Request, call_next):
    if (
        request.method in {"POST", "PUT", "PATCH", "DELETE"}
        and request.cookies.get(SESSION_COOKIE_NAME)
        and not request.headers.get("authorization")
    ):
        origin = request.headers.get("origin")
        allowed_origins = {item.strip() for item in settings.cors_origins.split(",") if item.strip()}
        if settings.environment.lower() == "production" and not origin:
            return JSONResponse(
                status_code=403,
                content={"detail": "Origin is required for cookie-authenticated mutations."},
            )
        if origin not in allowed_origins:
            return JSONResponse(
                status_code=403,
                content={"detail": "Request origin is not allowed for this session."},
            )
    return await call_next(request)


@app.get("/api/health")
async def health():
    if settings.environment.lower() == "production" and not manager.shared_pubsub_connected:
        return JSONResponse(status_code=503, content={"status": "unavailable", "dependency": "redis-websocket-pubsub"})
    return {"status": "ok"}


app.include_router(auth.router)
app.include_router(matches.router)
app.include_router(predictions.router)
app.include_router(chat.router)
app.include_router(ask.router)
app.include_router(admin.router)
app.include_router(admin.legacy_router)
app.include_router(cricket.router)


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket, matchId: str = Query(...), since: int = Query(0, ge=0)):
    origin = websocket.headers.get("origin")
    allowed_origins = {item.strip() for item in settings.cors_origins.split(",")}
    if origin and origin not in allowed_origins:
        await websocket.close(code=4403, reason="Origin not allowed")
        return
    async with SessionLocal() as db:
        exists = await db.get(Match, matchId)
        if exists is None:
            await websocket.close(code=4404, reason="Match not found")
            return
    try:
        async with SessionLocal() as db:
            await manager.connect_and_replay(matchId, since, websocket, db)
        while True:
            message = await websocket.receive_text()
            if message == "ping":
                await websocket.send_json({"type": "pong"})
    except WebSocketDisconnect:
        pass
    finally:
        manager.disconnect(matchId, websocket)


@app.websocket("/ws/cricket")
async def cricket_websocket_endpoint(websocket: WebSocket, matchId: str = Query(...)):
    origin = websocket.headers.get("origin")
    allowed_origins = {item.strip() for item in settings.cors_origins.split(",")}
    if origin and origin not in allowed_origins:
        await websocket.close(code=4403, reason="Origin not allowed")
        return
    try:
        await cricket_sync.refresh()
    except CricketProviderError:
        await websocket.close(code=1013, reason="Cricket provider unavailable")
        return
    if not cricket_sync.contains(matchId):
        await websocket.close(code=4404, reason="Provider match not found")
        return
    channel = f"cricket:{matchId}"
    try:
        await manager.connect(channel, websocket)
        while True:
            message = await websocket.receive_text()
            if message == "ping":
                await websocket.send_json({"type": "pong"})
    except WebSocketDisconnect:
        pass
    finally:
        manager.disconnect(channel, websocket)
