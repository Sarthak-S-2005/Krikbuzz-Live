from pathlib import Path
import re
from typing import Annotated, Literal, Self
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

ENV_FILE = Path(__file__).resolve().parents[3] / ".env"


class DatabaseSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ENV_FILE, env_file_encoding="utf-8", extra="ignore",
        hide_input_in_errors=True,
    )

    database_url: SecretStr

    @field_validator("database_url")
    @classmethod
    def require_postgres(cls, value: SecretStr) -> SecretStr:
        try:
            url = make_url(value.get_secret_value())
        except (ArgumentError, ValueError):
            raise ValueError("Set DATABASE_URL to a valid PostgreSQL URL.") from None
        if url.drivername != "postgresql+psycopg" or not url.database:
            raise ValueError("Use a postgresql+psycopg URL with a database name.")
        return value


class Settings(DatabaseSettings):
    app_env: Literal["development", "production"] = "development"
    public_origin: str | None = None
    jwt_secret: Annotated[SecretStr, Field(min_length=43)]
    jwt_ttl_minutes: Annotated[int, Field(ge=1, le=1440)] = 60
    cors_origins: list[str] = []
    competition_demo_enabled: bool = True
    cricket_provider: Literal["disabled", "cricketdata"] = "disabled"
    cricket_api_key: SecretStr | None = None
    cricket_base_url: str = "https://api.cricapi.com/v1"
    cricket_sync_enabled: bool = False
    cricket_timeout_seconds: Annotated[float, Field(ge=0.1, le=10, allow_inf_nan=False)] = 5
    cricket_daily_request_budget: Annotated[int, Field(ge=1, le=10000)] = 80
    cricket_sync_interval_seconds: Annotated[int, Field(ge=60, le=86400)] = 3600
    cricket_stale_after_seconds: Annotated[int, Field(ge=60, le=172800)] = 7200
    cricket_max_pages: Annotated[int, Field(ge=1, le=4)] = 2
    cricket_max_retries: Annotated[int, Field(ge=0, le=1)] = 1
    cricket_advanced_feeds: tuple[Literal["scorecard", "squads"], ...] = ()

    @field_validator("cricket_base_url")
    @classmethod
    def validate_cricket_url(cls, value: str) -> str:
        parts = urlsplit(value)
        if (parts.scheme != "https" or not parts.hostname or parts.username is not None
                or "?" in value or "#" in value or any(char.isspace() for char in value)):
            raise ValueError("Use an HTTPS cricket API base URL without credentials, query or fragment.")
        _ = parts.port
        return value.rstrip("/")

    @field_validator("cors_origins")
    @classmethod
    def require_explicit_origins(cls, origins: list[str]) -> list[str]:
        for origin in origins:
            parts = urlsplit(origin)
            if (
                parts.scheme not in {"http", "https"}
                or not parts.hostname
                or parts.username is not None
                or parts.path or parts.query or parts.fragment
                or origin != f"{parts.scheme}://{parts.netloc}"
                or "*" in origin
            ):
                raise ValueError("CORS_ORIGINS must contain explicit HTTP(S) origins without paths.")
            _ = parts.port  # Validate any supplied port.
        return origins

    @model_validator(mode="after")
    def require_production_settings(self) -> Self:
        if self.app_env != "production":
            return self
        origin = urlsplit(self.public_origin or "")
        if (
            origin.scheme != "https"
            or not origin.hostname
            or not re.fullmatch(r"[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?", origin.hostname)
            or origin.port == 443
            or self.public_origin != f"https://{origin.hostname}" + (f":{origin.port}" if origin.port else "")
        ):
            raise ValueError("Set PUBLIC_ORIGIN to the canonical HTTPS origin, without a path or default port.")
        if any(not value.startswith("https://") for value in self.cors_origins):
            raise ValueError("Production CORS_ORIGINS must use HTTPS.")
        secret = self.jwt_secret.get_secret_value()
        if not re.fullmatch(r"[A-Za-z0-9_-]{43,256}", secret) or len(set(secret)) < 16:
            raise ValueError("Generate a production JWT_SECRET with secrets.token_urlsafe(48).")
        url = make_url(self.database_url.get_secret_value())
        if not url.host or not url.username or not url.password or url.password == "REPLACE_ME":
            raise ValueError("Production DATABASE_URL requires an explicit host and database credentials.")
        return self
