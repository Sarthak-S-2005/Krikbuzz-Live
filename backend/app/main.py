from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from fastapi import FastAPI, Response
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.api.auth import router as auth_router
from app.api.intelligence import router as intelligence_router
from app.api.chat import router as chat_router
from app.api.cricket_discovery import router as cricket_discovery_router
from app.api.external_cricket import router as external_cricket_router
from app.api.favorites import router as favorites_router
from app.api.competition import BallHub, router as competition_router
from app.api.predictions import router as predictions_router
from app.api.matches import admin as match_admin_router, router as matches_router
from app.core.config import Settings
from app.core.database import database_engine
from app.core.errors import register_error_handlers
from app.core.production import ProductionMiddleware
from app.services.ai.assistant import AskLimits
from app.services.ai.providers import AISettings, Intelligence, load_settings
from app.services.ai.worker import AIWorker
from app.services.external_cricket.cricketdata import configured_provider
from app.services.external_cricket.discovery import DiscoveryCache
from app.services.external_cricket.sync import CricketSync
from app.services.live import MatchHub, router as live_router
from app.services.competition import CompetitionDemo, demo_current
from app.services.simulator import MatchSimulator


def create_app(settings: Settings | None = None, *, ai_settings: AISettings | None = None) -> FastAPI:
    config, config_valid = ((ai_settings, True) if ai_settings is not None else
                            load_settings() if settings is None else (AISettings.model_construct(), True))
    settings = settings or Settings()
    production = settings.app_env == "production"
    migrations = ScriptDirectory(Path(__file__).resolve().parents[1] / "alembic")
    expected_heads = set(migrations.get_heads())
    engine = database_engine(settings.database_url)
    factory = sessionmaker(engine, expire_on_commit=False)
    provider = configured_provider(settings)
    hub = BallHub()
    insight_hub = MatchHub()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        demo = app.state.competition_demo = CompetitionDemo(factory, hub)
        simulator = app.state.simulator = MatchSimulator(factory, hub)
        cricket_sync = app.state.cricket_sync = CricketSync(factory, provider, settings) if provider else None
        async with httpx.AsyncClient(follow_redirects=False, trust_env=False) as http:
            app.state.intelligence = Intelligence(config, http, valid=config_valid, factory=factory)
            app.state.ask_limits = AskLimits()
            worker = app.state.ai_worker = AIWorker(factory, app.state.intelligence, insight_hub)
            worker.start()
            if settings.competition_demo_enabled:
                demo.start()
            if cricket_sync:
                cricket_sync.start()
            try:
                yield
            finally:
                try:
                    await demo.shutdown()
                    await simulator.shutdown()
                finally:
                    try:
                        await worker.shutdown()
                    finally:
                        try:
                            if cricket_sync:
                                await cricket_sync.shutdown()
                        finally:
                            engine.dispose()

    app = FastAPI(
        title="Krikbuzz Live", lifespan=lifespan,
        docs_url=None if production else "/docs",
        redoc_url=None if production else "/redoc",
        openapi_url=None if production else "/openapi.json",
    )
    app.state.settings = settings
    app.state.cricket_sync = None
    app.state.cricket_discovery = DiscoveryCache()
    app.state.session_factory = factory
    app.state.match_hub = hub
    app.state.chat_hub = MatchHub()
    app.state.insight_hub = insight_hub
    register_error_handlers(app)
    if production:
        app.add_middleware(ProductionMiddleware, origins={settings.public_origin, *settings.cors_origins})
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST", "PUT", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )
    if production:
        app.add_middleware(
            TrustedHostMiddleware, allowed_hosts=[urlsplit(settings.public_origin).hostname],
            www_redirect=False,
        )
    app.include_router(auth_router)
    app.include_router(favorites_router)
    app.include_router(external_cricket_router)
    app.include_router(cricket_discovery_router)
    app.include_router(competition_router)
    app.include_router(matches_router)
    app.include_router(match_admin_router)
    app.include_router(live_router)
    app.include_router(predictions_router)
    app.include_router(chat_router)
    app.include_router(intelligence_router)

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/ready")
    def ready(response: Response) -> dict[str, str]:
        response.headers["Cache-Control"] = "no-store"
        worker = app.state.ai_worker.task
        try:
            with engine.connect() as connection:
                current = set(MigrationContext.configure(connection).get_current_heads())
                demo = app.state.competition_demo.task
                demo_ready = not settings.competition_demo_enabled or (
                    current == expected_heads and demo and not demo.done() and demo_current(connection)
                )
            if current == expected_heads and worker and not worker.done() and demo_ready:
                return {"status": "ready"}
        except SQLAlchemyError:
            pass
        response.status_code = 503
        return {"status": "unavailable"}

    return app
