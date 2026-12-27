"""Single-process Render service behind the platform's HTTPS edge."""
import os
from pathlib import Path

import certifi
import uvicorn
from alembic import command
from alembic.config import Config
from fastapi import HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.engine import make_url

from app.core.config import Settings
from app.main import create_app

ROOT = Path(__file__).resolve().parents[1]


def configure():
    os.environ["APP_ENV"] = "production"
    if not os.environ.get("PUBLIC_ORIGIN"):
        os.environ["PUBLIC_ORIGIN"] = "https://" + os.environ["RENDER_EXTERNAL_HOSTNAME"]
    raw = os.environ["DATABASE_URL"]
    url = make_url(raw)
    if url.drivername not in {"postgresql", "postgresql+psycopg"} or not url.host:
        raise ValueError("Use the direct Neon PostgreSQL URI.")
    if "-pooler." in url.host or url.query.get("sslmode") not in {"require", "verify-full"}:
        raise ValueError("Use a direct connection with sslmode=require or verify-full.")
    url = url.set(drivername="postgresql+psycopg").update_query_dict(
        {"sslmode": "verify-full", "sslrootcert": certifi.where()}
    )
    os.environ["DATABASE_URL"] = url.render_as_string(hide_password=False)
    Settings()  # Validate production secrets and origin before running migrations.


def site(public: Path):
    app = create_app()
    app.mount("/assets", StaticFiles(directory=public / "assets"))

    @app.get("/{path:path}")
    def frontend(path: str):
        if path.split("/", 1)[0] in {"api", "ws", "assets"}:
            raise HTTPException(status_code=404)
        return FileResponse(public / "index.html", headers={"Cache-Control": "no-cache"})

    # Render terminates TLS. Preserve canonical schemes for same-origin socket checks.
    async def edge(scope, receive, send):
        if scope["type"] in {"http", "websocket"}:
            scope["scheme"] = "wss" if scope["type"] == "websocket" else "https"

        async def secure(message):
            if message["type"] == "http.response.start":
                headers = message["headers"]
                headers.extend([
                    (b"strict-transport-security", b"max-age=31536000"),
                    (b"x-content-type-options", b"nosniff"),
                    (b"x-frame-options", b"DENY"),
                    (b"referrer-policy", b"same-origin"),
                    (b"permissions-policy", b"camera=(), microphone=(), geolocation=()"),
                    (b"content-security-policy", b"default-src 'self'; img-src 'self' data:; "
                     b"style-src 'self' 'unsafe-inline'; connect-src 'self' wss://" +
                     app.state.settings.public_origin[8:].encode() +
                     b"; base-uri 'none'; form-action 'self'; frame-ancestors 'none'; object-src 'none'"),
                ])
            await send(message)

        await app(scope, receive, secure)

    return edge


if __name__ == "__main__":
    configure()
    command.upgrade(Config(str(ROOT / "alembic.ini")), "head")
    uvicorn.run(
        site(ROOT / "public"), host="0.0.0.0", port=int(os.environ["PORT"]),
        workers=1, ws="wsproto", ws_max_size=4096, limit_concurrency=384,
        timeout_graceful_shutdown=15, server_header=False, proxy_headers=False,
    )
