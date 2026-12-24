import asyncio
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from starlette.websockets import WebSocketDisconnect

from app.core.config import Settings
from app.core.production import AUTH_PER_ADDRESS, BODY_BYTES, ProductionMiddleware
from app.main import create_app

ORIGIN = "https://score.example.test"


def production_settings(jwt_secret, /, **overrides):
    return Settings(_env_file=None, **{
        "app_env": "production",
        "public_origin": ORIGIN,
        "cors_origins": [ORIGIN],
        "jwt_secret": jwt_secret,
        "database_url": "postgresql+psycopg://krikbuzz_app:fixture@127.0.0.1:1/krikbuzz_live_test",
        **overrides,
    })


@pytest.fixture
def production_client(jwt_secret):
    with TestClient(create_app(production_settings(jwt_secret)), base_url=ORIGIN) as client:
        yield client


@pytest.mark.parametrize("override, field", [
    ({"public_origin": None}, "PUBLIC_ORIGIN"),
    ({"public_origin": "http://score.example.test"}, "PUBLIC_ORIGIN"),
    ({"cors_origins": ["http://localhost:5173"]}, "CORS_ORIGINS"),
    ({"jwt_secret": "x" * 48}, "JWT_SECRET"),
    ({"database_url": "postgresql+psycopg://krikbuzz_app@db/krikbuzz_live"}, "DATABASE_URL"),
])
def test_production_rejects_invalid_settings(jwt_secret, override, field):
    with pytest.raises(ValidationError, match=field):
        production_settings(jwt_secret, **override)


def test_production_routes_and_unreachable_database(production_client):
    health = production_client.get("/api/health")
    assert health.json() == {"status": "ok"}
    assert health.headers["Cache-Control"] == "no-store"
    assert production_client.get("/api/health", headers={"Host": "untrusted.example.test"}).status_code == 400
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert production_client.get(path).status_code == 404
    ready = production_client.get("/api/ready")
    assert (ready.status_code, ready.json()) == (503, {"status": "unavailable"})


def test_ready_requires_the_current_migration(db_client, monkeypatch):
    assert db_client.get("/api/ready").json() == {"status": "ready"}
    monkeypatch.setattr("app.main.MigrationContext.get_current_heads", lambda _: ("0004",))
    assert db_client.get("/api/ready").status_code == 503


def test_production_bounds_request_bodies_and_authentication_attempts(production_client):
    path = f"/api/matches/{uuid4()}/chat"
    body = [b"x" * (BODY_BYTES // 2), b"x" * (BODY_BYTES // 2), b"x"]
    assert production_client.post(path, content=iter(body)).status_code == 413
    for index in range(AUTH_PER_ADDRESS):
        route = "login" if index % 2 else "signup"
        assert production_client.post(f"/api/auth/{route}", json={}).status_code == 422
    limited = production_client.post("/api/auth/login", json={}, headers={"X-Forwarded-For": "192.0.2.1"})
    assert limited.status_code == 429
    assert int(limited.headers["Retry-After"]) > 0


def test_official_stream_has_an_independent_address_budget():
    frames = []

    async def accepted(scope, receive, send):
        await send({"type": "websocket.accept"})

    async def capture(frame):
        frames.append(frame["type"])

    async def exercise():
        policy = ProductionMiddleware(accepted, origins={ORIGIN})
        address = "127.0.0.1"
        policy.competition_counts[address] = policy.socket_total = 50
        scope = {"type": "websocket", "client": (address, 3000), "headers": [(b"origin", ORIGIN.encode())]}
        await policy({**scope, "path": "/ws/chat/demo"}, None, capture)
        await policy({**scope, "path": "/ws"}, None, capture)
        await policy({**scope, "path": "/ws", "headers": [(b"origin", b"https://other.test")]}, None, capture)
        policy.competition_counts[address] = policy.socket_total = 64
        await policy({**scope, "path": "/ws"}, None, capture)
        assert policy.socket_total == 64 and not policy.socket_counts

    asyncio.run(exercise())
    assert frames == ["websocket.accept", "websocket.accept", "websocket.close", "websocket.close"]


@pytest.mark.parametrize("stream", ["matches", "chat", "insights"])
def test_production_websocket_origin(production_client, stream):
    path = f"wss://score.example.test/ws/{stream}/invalid-id"
    for headers in ({}, {"Origin": "https://untrusted.example.test"}):
        with pytest.raises(WebSocketDisconnect) as error:
            with production_client.websocket_connect(path, headers=headers):
                pytest.fail("Unexpected upgrade.")
        assert error.value.code == 1008
    with production_client.websocket_connect(path, headers={"Origin": ORIGIN}) as socket:
        assert socket.receive_json()["type"] == "error"
        with pytest.raises(WebSocketDisconnect) as error:
            socket.receive_json()
        assert error.value.code == 4400
