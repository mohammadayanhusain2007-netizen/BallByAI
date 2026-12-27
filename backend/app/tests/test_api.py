import sys
import uuid
from pathlib import Path
from sqlalchemy import select
import pytest
from pydantic import ValidationError

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from app.main import app
from app.services.scoring import calculate_outcome, innings_is_complete, next_prediction_over, prediction_points
from app.config import Settings

TEST_ORIGIN = "http://127.0.0.1:5173"


def test_health():
    with TestClient(app) as client:
        response = client.get("/api/health")
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}


def test_match_and_balls():
    with TestClient(app) as client:
        assert client.get("/api/matches").status_code == 200
        match = client.get("/api/matches/demo")
        assert match.status_code == 200
        assert match.json()["match"]["isDemo"] is True
        latest_seq = match.json()["latestSeq"]
        balls = client.get(f"/api/matches/demo/balls?since={max(0, latest_seq - 3)}")
        assert balls.status_code == 200
        assert isinstance(balls.json()["balls"], list)
        sequences = [ball["seq"] for ball in balls.json()["balls"]]
        assert sequences == sorted(sequences)
        assert client.get("/api/matches/demo/leaderboard").status_code == 200
        assert client.get("/api/matches/demo/chat").status_code == 200
        scorecard = client.get("/api/matches/demo/scorecard")
        assert scorecard.status_code == 200
        assert scorecard.json()["source"] == "synthetic demo simulator"
        assert isinstance(scorecard.json()["innings"], list)
        assert client.get("/docs").status_code == 200


def test_signup_duplicate_prevention():
    with TestClient(app) as client:
        payload = {"email": f"qa-duplicate-{uuid.uuid4()}@example.com", "password": "SecurePassword123", "name": "QA User"}
        first = client.post("/api/auth/signup", json=payload)
        second = client.post(
            "/api/auth/signup",
            json={**payload, "email": payload["email"].upper()},
            headers={"Origin": TEST_ORIGIN},
        )
        assert first.status_code == 200
        assert second.status_code == 409
        login = client.post(
            "/api/auth/login",
            json={"email": payload["email"].upper(), "password": payload["password"]},
            headers={"Origin": TEST_ORIGIN},
        )
        assert login.status_code == 200
        assert login.json()["user"]["role"] == "fan"
        assert client.post(
            "/api/auth/login",
            json={"email": payload["email"], "password": "wrong"},
            headers={"Origin": TEST_ORIGIN},
        ).status_code == 401


def test_auth_uses_http_only_cookie_and_me_endpoint():
    with TestClient(app) as client:
        response = client.post("/api/auth/signup", json={
            "email": f"qa-cookie-{uuid.uuid4()}@example.com",
            "password": "SecurePassword123",
            "name": "Cookie User",
        })
        assert response.status_code == 200
        assert "token" not in response.json()
        assert "HttpOnly" in response.headers["set-cookie"]
        assert response.json()["user"]["role"] == "fan"
        assert client.get("/api/auth/me").json()["user"]["name"] == "Cookie User"
        assert client.post(
            "/api/matches/demo/chat",
            json={"text": "missing origin"},
        ).status_code == 403
        logout = client.post("/api/auth/logout", headers={"Origin": TEST_ORIGIN})
        assert logout.status_code == 200
        assert logout.json()["revoked"] is True


def test_invalid_prediction_bucket():
    with TestClient(app) as client:
        payload = {"email": f"qa-prediction-{uuid.uuid4()}@example.com", "password": "SecurePassword123", "name": "QA User"}
        signup = client.post("/api/auth/signup", json=payload)
        response = client.post(
            "/api/matches/demo/predictions",
            headers={"Origin": TEST_ORIGIN},
            json={"innings": 1, "over": 1, "bucket": "invalid"},
        )
        assert response.status_code == 422


def test_chat_moderation_rate_limit_and_persistence():
    with TestClient(app) as client:
        signup = client.post("/api/auth/signup", json={
            "email": f"qa-chat-{uuid.uuid4()}@example.com",
            "password": "SecurePassword123",
            "name": "QA Chat Fan",
        })
        headers = {"Origin": TEST_ORIGIN}
        blocked = client.post("/api/matches/demo/chat", headers=headers, json={"text": "you idiot"})
        assert blocked.status_code == 422
        allowed = [
            client.post("/api/matches/demo/chat", headers=headers, json={"text": f"QA message {index}"})
            for index in range(4)
        ]
        assert all(response.status_code == 200 for response in allowed)
        limited = client.post("/api/matches/demo/chat", headers=headers, json={"text": "one too many"})
        assert limited.status_code == 429
        history = client.get("/api/matches/demo/chat").json()["messages"]
        assert any(message["name"] == "QA Chat Fan" for message in history)


def test_scoring_rules_for_extras_and_wickets():
    assert calculate_outcome(runs=4).runs == 4
    assert calculate_outcome(is_wide=True).runs == 1
    assert calculate_outcome(is_noball=True).runs == 1
    wicket = calculate_outcome(is_wicket=True)
    assert wicket.runs == 0
    assert wicket.is_wicket
    assert prediction_points("6-10", 6) == 10
    assert prediction_points("0-5", 8) == 3
    assert prediction_points("0-5", 12) == 0
    assert innings_is_complete(120, 0, 100, 150)
    assert innings_is_complete(30, 10, 25, 150)
    assert innings_is_complete(30, 3, 150, 150)
    assert not innings_is_complete(30, 3, 149, 150)
    assert [next_prediction_over(balls) for balls in (0, 1, 5, 6, 17, 18)] == [1, 2, 2, 2, 4, 4]
    with pytest.raises(ValueError):
        next_prediction_over(-1)


@pytest.mark.asyncio
@pytest.mark.parametrize("match_status", ["completed", "abandoned", "upcoming"])
async def test_predictions_are_rejected_for_non_live_matches(match_status):
    from fastapi import HTTPException
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    from app.database import Base
    from app.models import Match, User
    from app.routers.predictions import create_prediction
    from app.schemas import PredictionRequest

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        user = User(id=f"user-{match_status}", email=f"{match_status}@example.com", name="Fan", password_hash="unused")
        session.add_all([
            user,
            Match(id=f"match-{match_status}", title="Official match", team_a="A", team_b="B", status=match_status),
        ])
        await session.commit()
        with pytest.raises(HTTPException) as error:
            await create_prediction(
                f"match-{match_status}",
                PredictionRequest(innings=1, over=1, bucket="0-5"),
                session,
                user,
            )
        assert error.value.status_code == 409
    await engine.dispose()


def test_auth_and_missing_match_statuses(monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "cricket_data_api_key", "")
    with TestClient(app) as client:
        assert client.post("/api/matches/demo/chat", json={"text": "Hi"}).status_code == 401
        assert client.get("/api/matches/missing/balls").status_code == 404
        assert client.get("/api/matches/missing/leaderboard").status_code == 404
        assert client.get("/api/matches/missing/chat").status_code == 404
        assert client.post("/api/matches/missing/ask", json={"question": "run rate"}).status_code == 404
        assert client.post("/api/matches/demo/simulate").status_code == 401
        assert client.post("/api/matches/demo/simulate", headers={"Authorization": "Bearer invalid"}).status_code == 401
        signup = client.post("/api/auth/signup", json={
            "email": f"qa-fan-{uuid.uuid4()}@example.com",
            "password": "SecurePassword123",
            "name": "QA Fan",
        })
        assert client.post(
            "/api/matches/demo/simulate",
            headers={"Origin": TEST_ORIGIN},
        ).status_code == 403
        assert client.get("/api/admin/overview").status_code == 403
        assert client.get("/api/admin/users").status_code == 403
        assert client.patch(
            "/api/admin/users/some-user/status",
            headers={"Origin": TEST_ORIGIN},
            json={"is_active": False},
        ).status_code == 403


def test_websocket_origin_policy():
    with TestClient(app) as client:
        with pytest.raises(WebSocketDisconnect) as error:
            with client.websocket_connect(
                "/ws?matchId=demo&since=0",
                headers={"origin": "http://evil.example"},
            ) as websocket:
                websocket.receive_json()
        assert error.value.code == 4403


def test_websocket_replay_with_allowed_origin():
    with TestClient(app) as client:
        latest_seq = client.get("/api/matches/demo").json()["latestSeq"]
        with client.websocket_connect(
            f"/ws?matchId=demo&since={max(0, latest_seq - 1)}",
            headers={"origin": "http://127.0.0.1:5173"},
        ) as websocket:
            event = websocket.receive_json()
            assert event["type"] == "ball"
            assert event["seq"] > max(0, latest_seq - 1)


def test_production_settings_reject_insecure_defaults():
    with pytest.raises(ValidationError):
        Settings(
            environment="production",
            database_url="sqlite+aiosqlite:///./unsafe.db",
            jwt_secret="local-development-only-secret-change-before-deployment",
        )


def test_production_provider_endpoints_require_https():
    common = {
        "environment": "production",
        "database_url": "postgresql+asyncpg://user:password@db/ballbyai",
        "jwt_secret": "a-production-test-secret-with-more-than-32-characters",
        "app_public_url": "https://ballbyai.example",
        "cors_origins": "https://ballbyai.example",
    }
    with pytest.raises(ValidationError, match="GEMINI_API_KEY is required"):
        Settings(**common, ai_provider="gemini", ai_enabled=True, gemini_api_key="")
    with pytest.raises(ValidationError, match="CRICKET_DATA_BASE_URL must use HTTPS"):
        Settings(**common, cricket_data_api_key="test-key", cricket_data_base_url="http://cricket.example/v1")


def test_provider_configuration_is_explicit(monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "cricket_data_api_key", "")
    with TestClient(app) as client:
        status = client.get("/api/cricket/provider")
        assert status.status_code == 200
        assert status.json()["configured"] is False
        matches = client.get("/api/cricket/matches")
        assert matches.status_code == 503
        assert "CRICKET_API_KEY" in matches.json()["detail"]


def test_provider_matches_are_separate_from_demo_data(monkeypatch):
    import app.routers.cricket as cricket_router
    import app.services.cricket_sync as sync_module

    class FakeProvider:
        async def all_matches(self):
            return await self.current_matches()

        async def current_matches(self):
            return [{
                "id": "provider-123",
                "name": "Verified provider match",
                "teams": ["Team A", "Team B"],
                "matchType": "T20",
                "status": "Live",
                "score": [{"inning": "Team A Inning 1", "r": 42, "w": 1, "o": 5}],
            }]

        async def match_info(self, match_id):
            return {"id": match_id, "name": "Verified provider match", "teams": ["Team A", "Team B"]}

        async def scorecard(self, match_id):
            return {"id": match_id, "scorecard": []}

    monkeypatch.setattr(sync_module, "provider", FakeProvider())
    monkeypatch.setattr(sync_module.cricket_sync, "updated_at", None)
    monkeypatch.setattr(sync_module.cricket_sync, "_last_poll", 0)
    with TestClient(app) as client:
        matches = client.get("/api/cricket/matches")
        assert matches.status_code == 200
        match = matches.json()["matches"][0]
        assert match["id"] == "provider-123"
        assert match["title"] == "Verified provider match"
        assert match["teams"] == ["Team A", "Team B"]
        assert match["status"] == "live"
        assert match["scores"][0]["r"] == 42
        assert match["isDemo"] is False


def test_provider_scorecard_and_ball_fallbacks_are_truthful(monkeypatch):
    import app.routers.cricket as cricket_router
    from app.cricket.provider import CricketProviderError

    class LimitedProvider:
        async def scorecard(self, match_id):
            raise CricketProviderError("Scorecard not found", 502)

        async def match_info(self, match_id):
            return {
                "id": match_id,
                "name": "Provider match",
                "teams": ["Team A", "Team B"],
                "score": [{"inning": "Team A innings", "r": 95, "w": 3, "o": 12}],
            }

    monkeypatch.setattr(cricket_router, "provider", LimitedProvider())
    with TestClient(app) as client:
        scorecard = client.get("/api/cricket/matches/provider-123/scorecard")
        assert scorecard.status_code == 200
        assert scorecard.json()["available"] is False
        assert scorecard.json()["score"][0]["r"] == 95
        balls = client.get("/api/cricket/matches/provider-123/balls")
        assert balls.status_code == 200
        assert balls.json()["available"] is False
        assert balls.json()["deliveries"] == []


def test_provider_ball_endpoint_uses_scorecard_deliveries_when_supplied(monkeypatch):
    import app.routers.cricket as cricket_router

    class BallProvider:
        async def scorecard(self, match_id):
            return {
                "id": match_id,
                "balls": [{"over": 1, "ball": 1, "runs": 4}],
            }

    monkeypatch.setattr(cricket_router, "provider", BallProvider())
    with TestClient(app) as client:
        response = client.get("/api/cricket/matches/provider-balls/balls")
        assert response.status_code == 200
        assert response.json()["available"] is True
        assert response.json()["deliveries"] == [{"over": 1, "ball": 1, "runs": 4}]


def test_provider_catalog_marks_last_known_data_stale_when_unavailable(monkeypatch):
    from datetime import datetime, timezone
    import app.routers.cricket as cricket_router
    from app.cricket.provider import CricketProviderRateLimitError

    match = {
        "id": "provider-stale",
        "title": "Earlier provider match snapshot",
        "teams": ["Team A", "Team B"],
        "format": "T20",
        "status": "live",
        "statusText": "Live",
        "venue": None,
        "date": None,
        "scores": [],
        "source": "Cricket Data API",
        "isDemo": False,
    }

    async def unavailable(force=False):
        raise CricketProviderRateLimitError("Provider quota reached.", retry_after=900)

    monkeypatch.setattr(cricket_router.cricket_sync, "matches", {match["id"]: match})
    monkeypatch.setattr(cricket_router.cricket_sync, "updated_at", datetime.now(timezone.utc))
    monkeypatch.setattr(cricket_router.cricket_sync, "refresh", unavailable)
    with TestClient(app) as client:
        response = client.get("/api/cricket/matches")
        assert response.status_code == 200
        assert response.json()["stale"] is True
        assert response.json()["matches"][0]["id"] == "provider-stale"
        assert "quota" in response.json()["providerError"].lower()


def test_ai_fallback_is_not_mislabeled_as_generated(monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "ai_provider", "fallback")
    monkeypatch.setattr(settings, "ai_enabled", False)
    with TestClient(app) as client:
        response = client.post("/api/matches/demo/ask", json={"question": "What is the run rate?"})
        assert response.status_code == 200
        assert response.json()["mode"] == "rule_based"
        assert response.json()["source"] == "synthetic demo match data"


def test_ai_provider_response_uses_mocked_provider(monkeypatch):
    import app.routers.ask as ask_router
    monkeypatch.setattr(ask_router, "get_ai_provider", lambda: object())

    async def fake_generate(prompt: str) -> str:
        assert "synthetic demo simulator" in prompt
        return "Mocked grounded analysis."

    monkeypatch.setattr(ask_router, "generate_ai", fake_generate)
    with TestClient(app) as client:
        response = client.post("/api/matches/demo/ask", json={"question": "Summarize this match."})
        assert response.status_code == 200
        assert response.json() == {
            "answer": "Mocked grounded analysis.",
            "mode": "ai",
            "source": "Google Gemini",
            "contextSource": "synthetic demo simulator",
        }


def test_ai_configuration_error_is_explicit(monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "ai_provider", "gemini")
    monkeypatch.setattr(settings, "ai_enabled", True)
    monkeypatch.setattr(settings, "gemini_api_key", "")
    with TestClient(app) as client:
        response = client.post("/api/matches/demo/ask", json={"question": "Analyze the match."})
        assert response.status_code == 503
        assert "GEMINI_API_KEY" in response.json()["detail"]


def test_ai_requests_are_rate_limited(monkeypatch):
    import app.routers.ask as ask_router
    from fastapi import HTTPException

    async def reject_request(key: str, limit: int, window_seconds: int):
        raise HTTPException(status_code=429, detail="Rate limit exceeded.")

    monkeypatch.setattr(ask_router, "enforce_rate_limit", reject_request)
    with TestClient(app) as client:
        response = client.post("/api/matches/demo/ask", json={"question": "What is the run rate?"})
        assert response.status_code == 429


def test_logout_revokes_new_session_token():
    with TestClient(app) as client:
        signup = client.post("/api/auth/signup", json={
            "email": f"qa-revoke-{uuid.uuid4()}@example.com",
            "password": "SecurePassword123",
            "name": "QA User",
        })
        assert client.get("/api/matches/demo/predictions").status_code == 200
        response = client.post("/api/auth/logout", headers={"Origin": TEST_ORIGIN})
        assert response.json()["revoked"] is True
        assert client.get("/api/matches/demo/predictions").status_code == 401


@pytest.mark.asyncio
async def test_admin_deactivation_invalidates_sessions_and_reactivation_does_not_restore_them(monkeypatch):
    from fastapi import HTTPException, Response
    from starlette.requests import Request
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    from app.database import Base
    from app.models import User
    from app.routers.admin import update_user_status
    import app.routers.auth as auth_router
    from app.schemas import LoginRequest
    from app.schemas import UserStatusUpdate
    from app.services.auth import create_token, get_current_user, hash_password

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async with factory() as session:
        admin = User(
            id="status-admin",
            email="status-admin@example.com",
            name="Admin",
            password_hash="unused",
            role="admin",
        )
        target = User(
            id="status-target",
            email="status-target@example.com",
            name="Target",
            password_hash=hash_password("SecurePassword123"),
        )
        session.add_all([admin, target])
        await session.commit()
        token = create_token(target.id, target.token_version)
        request = Request({
            "type": "http",
            "method": "GET",
            "path": "/api/auth/me",
            "headers": [(b"cookie", f"ballbyai_session={token}".encode())],
        })

        assert await update_user_status(target.id, UserStatusUpdate(is_active=False), session, admin) == {
            "id": target.id,
            "isActive": False,
        }
        with pytest.raises(HTTPException) as inactive_error:
            await get_current_user(request, None, session)
        assert inactive_error.value.status_code == 401

        async def allow_login_rate_limit(*args, **kwargs):
            return None

        monkeypatch.setattr(auth_router, "enforce_rate_limit", allow_login_rate_limit)
        login_request = Request({
            "type": "http",
            "method": "POST",
            "path": "/api/auth/login",
            "headers": [],
            "client": ("127.0.0.1", 5000),
        })
        with pytest.raises(HTTPException) as disabled_login_error:
            await auth_router.login(
                LoginRequest(email="status-target@example.com", password="SecurePassword123"),
                login_request,
                Response(),
                session,
            )
        assert disabled_login_error.value.status_code == 403

        assert await update_user_status(target.id, UserStatusUpdate(is_active=True), session, admin) == {
            "id": target.id,
            "isActive": True,
        }
        with pytest.raises(HTTPException) as stale_error:
            await get_current_user(request, None, session)
        assert stale_error.value.status_code == 401
        assert "no longer valid" in stale_error.value.detail

        fresh_token = create_token(target.id, target.token_version)
        fresh_request = Request({
            "type": "http",
            "method": "GET",
            "path": "/api/auth/me",
            "headers": [(b"cookie", f"ballbyai_session={fresh_token}".encode())],
        })
        assert (await get_current_user(fresh_request, None, session)).id == target.id
    await engine.dispose()


def test_legacy_token_without_revocation_id_is_rejected():
    from datetime import datetime, timedelta, timezone
    import jwt
    from app.config import settings

    token = jwt.encode(
        {"sub": "legacy-user", "exp": datetime.now(timezone.utc) + timedelta(days=1)},
        settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
    )
    with TestClient(app) as client:
        response = client.get(
            "/api/matches/demo/predictions",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 401


def test_websocket_broadcasts_persisted_chat_message():
    with TestClient(app) as client:
        signup = client.post("/api/auth/signup", json={
            "email": f"qa-chat-ws-{uuid.uuid4()}@example.com",
            "password": "SecurePassword123",
            "name": "WebSocket Fan",
        })
        latest_seq = client.get("/api/matches/demo").json()["latestSeq"]
        with client.websocket_connect(
            f"/ws?matchId=demo&since={latest_seq}",
            headers={"origin": "http://127.0.0.1:5173"},
        ) as websocket:
            response = client.post(
                "/api/matches/demo/chat",
                headers={"Origin": TEST_ORIGIN},
                json={"text": f"broadcast-{uuid.uuid4()}"},
            )
            assert response.status_code == 200
            for _ in range(60):
                event = websocket.receive_json()
                if event.get("type") == "chat" and event["message"]["id"] == response.json()["id"]:
                    assert event["message"]["name"] == "WebSocket Fan"
                    break
            else:
                pytest.fail("The persisted chat message was not broadcast to the connected client.")


@pytest.mark.asyncio
async def test_websocket_pubsub_broadcasts_across_manager_instances(monkeypatch):
    import asyncio
    import app.websocket.manager as websocket_manager
    from collections import defaultdict

    class Bus:
        subscribers = defaultdict(set)

    class FakePubSub:
        def __init__(self):
            self.queue = asyncio.Queue()
            self.channel = None

        async def subscribe(self, channel):
            self.channel = channel
            Bus.subscribers[channel].add(self)

        async def listen(self):
            while True:
                message = await self.queue.get()
                if message is None:
                    return
                yield message

        async def aclose(self):
            if self.channel:
                Bus.subscribers[self.channel].discard(self)
            self.queue.put_nowait(None)

    class FakeRedis:
        async def ping(self):
            return True

        def pubsub(self):
            return FakePubSub()

        async def publish(self, channel, data):
            for subscriber in list(Bus.subscribers[channel]):
                subscriber.queue.put_nowait({"type": "message", "data": data})

        async def aclose(self):
            return None

    class RedisFactory:
        @staticmethod
        def from_url(*args, **kwargs):
            return FakeRedis()

    class FakeWebSocket:
        def __init__(self):
            self.messages = asyncio.Queue()

        async def accept(self):
            return None

        async def send_json(self, payload):
            await self.messages.put(payload)

    monkeypatch.setattr(websocket_manager, "Redis", RedisFactory)
    first = websocket_manager.ConnectionManager()
    second = websocket_manager.ConnectionManager()
    first_socket = FakeWebSocket()
    second_socket = FakeWebSocket()
    await first.start_shared("redis://unused")
    await second.start_shared("redis://unused")
    await first.connect("match:one", first_socket)
    await second.connect("match:one", second_socket)
    await first.broadcast_ball("match:one", {"type": "ball", "seq": 1})
    received = await asyncio.wait_for(second_socket.messages.get(), timeout=1)
    assert received == {"type": "ball", "seq": 1}
    await first.stop_shared()
    await second.stop_shared()


@pytest.mark.asyncio
async def test_prediction_points_are_written_for_correct_and_incorrect_answers():
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    from app.database import Base
    from app.models import Ball, Innings, Match, Prediction, User
    from app.simulator.demo import demo_simulator

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    async with session_factory() as session:
        session.add_all([
            Match(id="demo", title="Test", team_a="A", team_b="B", format="T20"),
            Innings(match_id="demo", number=1, batting_team="A", bowling_team="B"),
            User(id="user-1", email="one@example.com", name="One", password_hash="not-used"),
            User(id="user-2", email="two@example.com", name="Two", password_hash="not-used"),
            Ball(
                match_id="demo", innings=1, seq=1, over=0, ball=1, runs=4, extras=0,
                is_wide=False, is_noball=False, is_wicket=False, batsman_runs=4,
                batsman="Batter", bowler="Bowler", text="4 runs",
            ),
            Prediction(match_id="demo", user_id="user-1", innings=1, over=1, bucket="0-5"),
            Prediction(match_id="demo", user_id="user-2", innings=1, over=1, bucket="11+"),
        ])
        await session.flush()
        await demo_simulator.score_predictions(session, innings_number=1, over=0)
        await session.commit()
        predictions = (await session.execute(
            select(Prediction).order_by(Prediction.user_id)
        )).scalars().all()
        assert [prediction.points for prediction in predictions] == [10, 0]
        predictions[1].points = 5
        await session.commit()
        await demo_simulator.score_predictions(session, innings_number=1, over=0)
        await session.commit()
        predictions = (await session.execute(
            select(Prediction).order_by(Prediction.user_id)
        )).scalars().all()
        assert [prediction.points for prediction in predictions] == [10, 5]
    await engine.dispose()


@pytest.mark.asyncio
async def test_admin_bootstrap_is_one_time_and_requires_secret(monkeypatch):
    import app.cli as cli
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    from app.config import settings
    from app.database import Base
    from app.models import AdminAuditLog, User

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(cli, "SessionLocal", factory)
    monkeypatch.setattr(settings, "admin_bootstrap_token", "one-time-test-secret")
    async with factory() as session:
        session.add(User(id="bootstrap-user", email="admin@example.com", name="Admin", password_hash="not-used"))
        await session.commit()

    with pytest.raises(RuntimeError, match="did not match"):
        await cli.bootstrap_admin("admin@example.com", "wrong")
    await cli.bootstrap_admin("admin@example.com", "one-time-test-secret")
    with pytest.raises(RuntimeError, match="already exists"):
        await cli.bootstrap_admin("admin@example.com", "one-time-test-secret")

    async with factory() as session:
        user = await session.get(User, "bootstrap-user")
        audit = (await session.execute(select(AdminAuditLog))).scalars().one()
        assert user.role == "admin"
        assert audit.action == "admin.bootstrap.completed"
    await engine.dispose()


@pytest.mark.asyncio
async def test_rate_limiter_rejects_excess_requests():
    from fastapi import HTTPException
    from app.services.rate_limit import enforce_rate_limit

    key = f"test-rate-limit:{uuid.uuid4()}"
    await enforce_rate_limit(key, limit=2, window_seconds=60)
    await enforce_rate_limit(key, limit=2, window_seconds=60)
    with pytest.raises(HTTPException) as error:
        await enforce_rate_limit(key, limit=2, window_seconds=60)
    assert error.value.status_code == 429


@pytest.mark.asyncio
async def test_gemini_provider_response_and_safe_error_mapping(monkeypatch):
    import httpx
    import app.ai.provider as ai_provider
    from app.config import settings

    monkeypatch.setattr(settings, "gemini_api_key", "test-gemini-secret")
    seen = []

    def success(request):
        seen.append((request.url.path, request.headers.get("x-goog-api-key")))
        return httpx.Response(200, json={
            "candidates": [{"content": {"parts": [{"text": "Grounded cricket analysis."}]}}]
        })

    client = httpx.AsyncClient(transport=httpx.MockTransport(success))
    monkeypatch.setattr(ai_provider, "_client", client)
    text = await ai_provider.GeminiProvider().generate("Use only this scorecard.")
    assert text == "Grounded cricket analysis."
    assert seen == [(f"/v1beta/models/{settings.ai_model}:generateContent", "test-gemini-secret")]
    await client.aclose()


@pytest.mark.asyncio
@pytest.mark.parametrize(("status_code", "expected"), [(400, 502), (401, 502), (429, 429), (503, 503)])
async def test_gemini_provider_maps_upstream_errors_without_response_body(monkeypatch, status_code, expected):
    import httpx
    import app.ai.provider as ai_provider
    from app.config import settings

    monkeypatch.setattr(settings, "gemini_api_key", "test-gemini-secret")
    client = httpx.AsyncClient(transport=httpx.MockTransport(
        lambda request: httpx.Response(status_code, json={"error": {"message": "sensitive provider body"}})
    ))
    monkeypatch.setattr(ai_provider, "_client", client)
    with pytest.raises(ai_provider.AIProviderError) as error:
        await ai_provider.GeminiProvider().generate("Test")
    assert error.value.status_code == expected
    assert "sensitive provider body" not in str(error.value)
    await client.aclose()


@pytest.mark.asyncio
async def test_gemini_prompt_requests_are_deduplicated(monkeypatch):
    import app.ai.provider as ai_provider
    from app.config import settings

    calls = 0

    class FakeProvider:
        async def generate(self, prompt):
            nonlocal calls
            calls += 1
            return "Cached response"

    monkeypatch.setattr(settings, "ai_enabled", True)
    monkeypatch.setattr(settings, "ai_provider", "gemini")
    monkeypatch.setattr(settings, "gemini_api_key", "test-gemini-secret")
    monkeypatch.setattr(ai_provider, "get_ai_provider", lambda: FakeProvider())
    monkeypatch.setattr(ai_provider, "_cache", {})
    assert await ai_provider.generate_ai("same prompt") == "Cached response"
    assert await ai_provider.generate_ai("same prompt") == "Cached response"
    assert calls == 1


@pytest.mark.asyncio
async def test_cricket_provider_does_not_retry_quota_and_retries_temporary_errors(monkeypatch):
    import httpx
    import app.cricket.provider as cricket_provider
    from app.config import settings

    monkeypatch.setattr(settings, "cricket_data_api_key", "test-cricket-secret")
    client = cricket_provider.CricketDataProvider()
    calls = 0

    def quota_response(request):
        nonlocal calls
        calls += 1
        return httpx.Response(429, json={"status": "failure", "reason": "quota"})

    client._client = httpx.AsyncClient(transport=httpx.MockTransport(quota_response))
    with pytest.raises(cricket_provider.CricketProviderRateLimitError):
        await client.current_matches()
    assert calls == 1
    with pytest.raises(cricket_provider.CricketProviderRateLimitError) as blocked:
        await client.match_info("provider-123")
    assert calls == 1
    assert blocked.value.retry_after == 60
    await client.close()

    calls = 0

    def temporary_then_success(request):
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(503, json={"detail": "temporary"})
        return httpx.Response(200, json={"status": "success", "data": []})

    client = cricket_provider.CricketDataProvider()
    client._client = httpx.AsyncClient(transport=httpx.MockTransport(temporary_then_success))
    assert await client.current_matches() == []
    assert calls == 2
    await client.close()


@pytest.mark.asyncio
async def test_cricket_provider_obeys_retry_after_and_opens_local_circuit(monkeypatch):
    import httpx
    import app.cricket.provider as cricket_provider
    from app.config import settings

    monkeypatch.setattr(settings, "cricket_data_api_key", "test-cricket-secret")
    client = cricket_provider.CricketDataProvider()
    calls = 0

    def limited(request):
        nonlocal calls
        calls += 1
        return httpx.Response(
            429,
            headers={"Retry-After": "120"},
            json={"status": "failure", "reason": "rate limit"},
        )

    client._client = httpx.AsyncClient(transport=httpx.MockTransport(limited))
    with pytest.raises(cricket_provider.CricketProviderRateLimitError) as first:
        await client.current_matches()
    with pytest.raises(cricket_provider.CricketProviderRateLimitError) as second:
        await client.match_info("provider-123")
    assert first.value.retry_after == 120
    assert 1 <= second.value.retry_after <= 120
    assert calls == 1
    await client.close()
