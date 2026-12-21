from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from secrets import token_urlsafe
from threading import Barrier
from uuid import UUID, uuid4

import jwt
import pytest
from pydantic import SecretStr

from app import admin
from app.core.security import ALGORITHM, AUDIENCE, ISSUER, issue_access_token, verify_password
from app.models.user import User

PUBLIC_FIELDS = {"id", "email", "name", "role", "created_at"}


def auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_health(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_cors_allows_only_configured_origin(client):
    headers = {"Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type"}
    endpoint = "/api/auth/login"
    allowed = client.options(endpoint, headers={**headers, "Origin": "http://localhost:5173"})
    denied = client.options(endpoint, headers={**headers, "Origin": "https://unlisted.example"})
    assert allowed.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert denied.status_code == 400
    assert "access-control-allow-origin" not in denied.headers


@pytest.mark.parametrize(
    ("field", "invalid"),
    [("email", "invalid-email"), ("password", "too-short"), ("name", "   "), ("name", "Bad\x00Name")],
)
def test_invalid_signup(client, signup_data, field, invalid):
    response = client.post("/api/auth/signup", json={**signup_data, field: invalid})
    assert response.status_code == 422
    assert field in response.json()["error"]["fields"]
    assert signup_data["password"] not in response.text


def test_signup_rejects_admin_field(client, signup_data):
    response = client.post("/api/auth/signup", json={**signup_data, "role": "admin"})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


@pytest.mark.parametrize("authorization", [None, "Basic credentials", "Bearer invalid.jwt.value"])
def test_me_rejects_missing_or_malformed_token(client, authorization):
    headers = {"Authorization": authorization} if authorization else {}
    response = client.get("/api/auth/me", headers=headers)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_expired_jwt(client, offline_settings):
    now = datetime.now(UTC)
    token = jwt.encode(
        {
            "sub": str(uuid4()), "iss": ISSUER, "aud": AUDIENCE,
            "iat": now - timedelta(minutes=2), "exp": now - timedelta(minutes=1),
        },
        offline_settings.jwt_secret.get_secret_value(),
        algorithm=ALGORITHM,
    )
    assert client.get("/api/auth/me", headers=auth_header(token)).status_code == 401


def test_jwt_signed_with_a_different_key(client, offline_settings):
    other_settings = offline_settings.model_copy(update={"jwt_secret": SecretStr(token_urlsafe(48))})
    token = issue_access_token(uuid4(), other_settings)
    assert client.get("/api/auth/me", headers=auth_header(token)).status_code == 401


def test_signup_normalizes_email_and_stores_argon2_hash(db_client, signup_data):
    response = db_client.post("/api/auth/signup", json=signup_data)
    assert response.status_code == 201
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert set(body) == {"token", "user"}
    assert set(body["user"]) == PUBLIC_FIELDS
    assert body["user"]["email"] == signup_data["email"].lower()
    assert body["user"]["name"] == "Cricket Fan"
    assert body["user"]["role"] == "fan"
    assert datetime.fromisoformat(body["user"]["created_at"]).utcoffset() is not None
    with db_client.app.state.session_factory() as session:
        saved_user = session.get(User, UUID(body["user"]["id"]))
        assert saved_user.password_hash.startswith("$argon2id$")
        assert verify_password(signup_data["password"], saved_user.password_hash)


def test_duplicate_normalized_signup(db_client, signup_data):
    assert db_client.post("/api/auth/signup", json=signup_data).status_code == 201
    response = db_client.post("/api/auth/signup", json={**signup_data, "email": signup_data["email"].upper()})
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "email_in_use"


def test_concurrent_duplicate_signup(db_client, signup_data):
    start = Barrier(2, timeout=5)

    def signup():
        start.wait()
        return db_client.post("/api/auth/signup", json=signup_data).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        requests = [pool.submit(signup) for _ in range(2)]
        assert sorted(request.result() for request in requests) == [201, 409]


def test_login_and_current_user(db_client, signup_data):
    signup = db_client.post("/api/auth/signup", json=signup_data).json()
    login_data = {"email": signup_data["email"].lower(), "password": signup_data["password"]}
    response = db_client.post("/api/auth/login", json=login_data)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json()["user"] == signup["user"]
    me = db_client.get("/api/auth/me", headers=auth_header(response.json()["token"]))
    assert me.status_code == 200
    assert me.json() == signup["user"]


def test_correct_email_with_wrong_password_and_unknown_email_match(db_client, signup_data):
    assert db_client.post("/api/auth/signup", json=signup_data).status_code == 201
    wrong_password = token_urlsafe(18)
    wrong = db_client.post("/api/auth/login", json={"email": signup_data["email"], "password": wrong_password})
    unknown = db_client.post("/api/auth/login", json={"email": "unknown-" + signup_data["email"], "password": wrong_password})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()
    assert wrong.json()["error"]["message"] == "Invalid email or password."


def test_signed_token_for_unknown_user(db_client, db_settings):
    token = issue_access_token(uuid4(), db_settings)
    assert db_client.get("/api/auth/me", headers=auth_header(token)).status_code == 401


def test_admin_dependency_denies_fans(db_client, signup_data):
    signup = db_client.post("/api/auth/signup", json=signup_data).json()
    response = db_client.get("/test/admin", headers=auth_header(signup["token"]))
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "forbidden"


def test_cli_provisions_admin_and_dependency_allows_access(db_client, db_settings, signup_data, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", db_settings.database_url.get_secret_value())
    monkeypatch.setattr(admin, "getpass", lambda _: signup_data["password"])
    monkeypatch.setattr("sys.argv", ["admin", "--email", signup_data["email"], "--name", signup_data["name"]])
    admin.main()
    login = db_client.post("/api/auth/login", json={k: signup_data[k] for k in ("email", "password")})
    assert login.status_code == 200
    assert login.json()["user"]["role"] == "admin"
    response = db_client.get("/test/admin", headers=auth_header(login.json()["token"]))
    assert response.status_code == 200
    assert response.json() == {"role": "admin"}
