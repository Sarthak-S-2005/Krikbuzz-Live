from os import environ
from pathlib import Path
from secrets import token_urlsafe
from typing import Annotated

import pytest
from alembic import command
from alembic.config import Config
from dotenv import dotenv_values
from fastapi import Depends
from fastapi.testclient import TestClient
from sqlalchemy import delete, text
from sqlalchemy.engine import make_url

from app.api.dependencies import require_admin
from app.core.config import ENV_FILE, Settings
from app.core.database import database_engine
from app.main import create_app
from app.models.user import User

TEST_DATABASE = "krikbuzz_live_test"
TEST_ROLE = "krikbuzz_app"


@pytest.fixture(scope="session")
def jwt_secret():
    return token_urlsafe(48)


@pytest.fixture(scope="session")
def offline_settings(jwt_secret):
    return Settings(
        _env_file=None,
        database_url=f"postgresql+psycopg://{TEST_ROLE}@127.0.0.1:1/{TEST_DATABASE}",
        jwt_secret=jwt_secret,
        competition_demo_enabled=False,
        cors_origins=["http://localhost:5173"],
    )


@pytest.fixture
def client(offline_settings):
    with TestClient(create_app(offline_settings)) as test_client:
        yield test_client


@pytest.fixture(scope="session")
def db_settings(jwt_secret):
    url = environ.get("TEST_DATABASE_URL", dotenv_values(ENV_FILE, interpolate=False).get("TEST_DATABASE_URL"))
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to enable PostgreSQL integration tests.")

    parsed = make_url(url)
    if (parsed.database, parsed.username) != (TEST_DATABASE, TEST_ROLE):
        pytest.fail("Integration tests require the dedicated database and application role.")
    settings = Settings(_env_file=None, database_url=url, jwt_secret=jwt_secret, competition_demo_enabled=False)
    engine = database_engine(settings.database_url)
    try:
        with engine.begin() as connection:
            actual = connection.execute(text("SELECT current_database(), current_user")).one()
            if tuple(actual) != (TEST_DATABASE, TEST_ROLE):
                pytest.fail("Connected database or user is outside the test scope.")
            config = Config(Path(__file__).resolve().parents[1] / "alembic.ini")
            config.attributes["connection"] = connection
            command.upgrade(config, "head")
    finally:
        engine.dispose()
    return settings


@pytest.fixture(scope="session")
def db_client(db_settings):
    app = create_app(db_settings)

    @app.get("/test/admin")
    def admin_only(user: Annotated[User, Depends(require_admin)]):
        return {"role": user.role}

    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def signup_data(request):
    data = {
        "email": f"Fan-{token_urlsafe(10)}@EXAMPLE.COM",
        "name": "  Cricket Fan  ",
        "password": token_urlsafe(18),
    }
    yield data
    test_client = request.node.funcargs.get("db_client")
    if test_client is not None:
        with test_client.app.state.session_factory.begin() as session:
            session.execute(delete(User).where(User.email == data["email"].lower()))
