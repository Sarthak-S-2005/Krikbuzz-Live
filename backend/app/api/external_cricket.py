from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Request

from app.core.database import DbSession
from app.core.errors import ApiError
from app.schemas.external_intelligence import MatchIntelligence, Tab
from app.services.external_cricket.intelligence import read_intelligence
from app.schemas.external_cricket import FixtureView, ProviderHealth, Window
from app.services.external_cricket.cricketdata import CricketDataProvider
from app.services.external_cricket.sync import CricketSync

router = APIRouter(prefix="/api/external-cricket", tags=["external cricket"])


def active_sync(request: Request) -> CricketSync | None:
    sync = request.app.state.cricket_sync
    # Only the registered real provider can publish rows through the public API.
    return sync if sync and sync.provider.name == CricketDataProvider.name else None


@router.get("/status")
def provider_status(request: Request, session: DbSession) -> ProviderHealth:
    sync = active_sync(request)
    return sync.health(session) if sync else ProviderHealth(status="disabled")


@router.get("/matches")
def list_fixtures(
    request: Request, session: DbSession, window: Window = "all",
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=10000)] = 0,
    priority: bool = False,
    q: Annotated[str, Query(max_length=120, pattern=r"^[^\x00-\x1f\x7f]*$")] = "",
    format: Annotated[str | None, Query(min_length=1, max_length=40, pattern=r"^[^\x00-\x1f\x7f]+$")] = None,
) -> list[FixtureView]:
    sync = active_sync(request)
    if not sync:
        return []
    ranks = None
    if priority:
        catalog = request.app.state.cricket_discovery.get(session, sync)
        ranks = {match.id: match.priority for match in catalog.fixtures if match.priority < 8}
    return sync.list_fixtures(session, window, limit, offset, search=q, format=format, ranks=ranks)


@router.get("/matches/{match_id}")
def match_detail(match_id: UUID, request: Request, session: DbSession) -> FixtureView:
    sync = active_sync(request)
    fixture = sync.match(session, match_id) if sync else None
    if fixture is None:
        raise ApiError(404, "external_match_not_found", "External match not found.")
    return fixture



@router.get("/matches/{match_id}/intelligence")
def match_intelligence(
    match_id: UUID, request: Request, session: DbSession, section: Tab = "summary",
    innings: Annotated[str | None, Query(max_length=400)] = None,
    over: Annotated[int | None, Query(ge=1, le=500)] = None,
    offset: Annotated[int, Query(ge=0, le=2000)] = 0,
    limit: Annotated[int, Query(ge=1, le=60)] = 30,
) -> MatchIntelligence:
    sync = active_sync(request)
    fixture = sync.match(session, match_id) if sync else None
    if fixture is None:
        raise ApiError(404, "external_match_not_found", "External match not found.")
    return read_intelligence(session, fixture, section, sync.provider.enrichment_feeds,
                             sync.clock(), sync.stale_after, innings, over, offset, limit)
