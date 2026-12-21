from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import sessionmaker

from app.api.auth import router as auth_router
from app.api.chat import router as chat_router
from app.api.predictions import router as predictions_router
from app.api.matches import admin as match_admin_router, router as matches_router
from app.core.config import Settings
from app.core.database import database_engine
from app.core.errors import register_error_handlers
from app.services.live import MatchHub, router as live_router
from app.services.simulator import MatchSimulator


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    engine = database_engine(settings.database_url)
    factory = sessionmaker(engine, expire_on_commit=False)
    hub = MatchHub()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        simulator = app.state.simulator = MatchSimulator(factory, hub)
        try:
            yield
        finally:
            try:
                await simulator.shutdown()
            finally:
                engine.dispose()

    app = FastAPI(title="Krikbuzz Live", lifespan=lifespan)
    app.state.settings = settings
    app.state.session_factory = factory
    app.state.match_hub = hub
    app.state.chat_hub = MatchHub()
    register_error_handlers(app)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST"],
        allow_headers=["Authorization", "Content-Type"],
    )
    app.include_router(auth_router)
    app.include_router(matches_router)
    app.include_router(match_admin_router)
    app.include_router(live_router)
    app.include_router(predictions_router)
    app.include_router(chat_router)

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return app
