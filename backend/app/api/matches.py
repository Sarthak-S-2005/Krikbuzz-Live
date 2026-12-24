from typing import Annotated, Literal
from uuid import UUID

from anyio import from_thread
from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import require_admin
from app.core.database import DbSession
from app.models.competition import DemoCycle
from app.schemas.cricket import (
    MAX_SEQUENCE, DeliveryInput, EventsPage, EventView, MatchAnalytics, MatchFormat,
    MatchInput, MatchStatus, MatchView,
    SimulatorInput, SimulatorView, Snapshot, StartInput, TeamInput, TeamView,
)
from app.services import matches
from app.services.competition import DEMO, ensure_manual
from app.services.scoring import CricketError

router = APIRouter(prefix="/api/matches", tags=["matches"])
admin = APIRouter(prefix="/api/admin", tags=["match administration"], dependencies=[Depends(require_admin)])


class DemoMatchView(MatchView):
    id: Literal["demo"]


@router.get("")
def list_matches(
    session: DbSession, limit: Annotated[int, Query(ge=1, le=50)] = 30,
    offset: Annotated[int, Query(ge=0, le=10000)] = 0,
    q: Annotated[str, Query(max_length=120, pattern=r"^[^\x00-\x1f\x7f]*$")] = "",
    status: MatchStatus | None = None,
    format: MatchFormat | None = None,
    live_first: bool = False,
    simulated: bool | None = None,
) -> list[DemoMatchView | MatchView]:
    listing = matches.list_matches(
        session, limit, offset, search=q, status=status, format=format, live_first=live_first, simulated=simulated,
    )
    offsets = dict(session.execute(select(DemoCycle.match_id, DemoCycle.sequence_offset).where(
        DemoCycle.match_id.in_([item.id for item in listing]),
    )).all()) if listing else {}
    return [DemoMatchView.model_validate({
        **item.model_dump(), "id": DEMO, "last_sequence": offsets[item.id] + item.last_sequence,
    }) if item.id in offsets else item for item in listing]


@router.get("/{match_id}")
def get_match(match_id: UUID, session: DbSession) -> Snapshot:
    return matches.snapshot(session, matches.get_match(session, match_id))


@router.get("/{match_id}/scorecard")
def get_scorecard(match_id: UUID, session: DbSession) -> MatchView:
    return matches.match_view(matches.get_match(session, match_id))


@router.get("/{match_id}/analytics")
def get_analytics(match_id: UUID, session: DbSession) -> MatchAnalytics:
    return matches.analytics(session, matches.get_match(session, match_id))


@router.get("/{match_id}/events")
def get_events(
    match_id: UUID, session: DbSession,
    since: Annotated[int, Query(ge=0, le=MAX_SEQUENCE)] = 0,
    limit: Annotated[int, Query(ge=1, le=200)] = matches.EVENT_PAGE_SIZE,
    before: Annotated[int | None, Query(ge=1, le=MAX_SEQUENCE)] = None,
) -> EventsPage:
    match = matches.get_match(session, match_id)
    if since > match.last_sequence or (before is not None and (since or before > match.last_sequence + 1)):
        raise CricketError("The event cursor is outside the match history.", code="invalid_sequence", status=422)
    if before is not None:
        start = max(0, before - 1 - limit)
        if before == 1:
            return EventsPage(events=[], next_since=0, has_more=False)
        page = matches.read_events(session, match_id, start, min(limit, before - 1))
        page.has_more = start > 0
        return page
    return matches.read_events(session, match_id, since, limit)


@admin.get("/teams")
def list_teams(session: DbSession) -> list[TeamView]:
    return matches.list_teams(session)


@admin.post("/teams", status_code=201)
def create_team(data: TeamInput, session: DbSession) -> TeamView:
    team = matches.create_team(session, data)
    session.commit()
    return team


@admin.post("/matches", status_code=201)
def create_match(data: MatchInput, session: DbSession) -> MatchView:
    match = matches.create_match(session, data)
    session.commit()
    return match


def commit_event(session: Session, request: Request, event) -> EventView:
    view = EventView.model_validate(event)
    session.commit()
    from_thread.run_sync(request.app.state.match_hub.notify, event.match_id)
    return view


@admin.post("/matches/{match_id}/start")
def start_match(match_id: UUID, data: StartInput, session: DbSession, request: Request) -> EventView:
    match = matches.get_match(session, match_id, write=True)
    ensure_manual(session, match_id)
    return commit_event(session, request, matches.start_match(session, match, data))


@admin.post("/matches/{match_id}/deliveries")
def submit_delivery(match_id: UUID, data: DeliveryInput, session: DbSession, request: Request) -> EventView:
    match = matches.get_match(session, match_id, write=True)
    ensure_manual(session, match_id)
    return commit_event(session, request, matches.submit_delivery(session, match, data))


@admin.post("/matches/{match_id}/innings")
def next_innings(match_id: UUID, session: DbSession, request: Request) -> EventView:
    match = matches.get_match(session, match_id, write=True)
    ensure_manual(session, match_id)
    return commit_event(session, request, matches.next_innings(session, match))


def simulator_match_status(match_id: UUID, session: DbSession) -> str:
    ensure_manual(session, match_id)
    status = matches.get_match(session, match_id).status
    session.rollback()  # Release the read lock and connection before simulator control can wait for a scorer.
    return status


@admin.get("/matches/{match_id}/simulator")
def simulator_status(match_id: UUID, session: DbSession, request: Request) -> SimulatorView:
    matches.get_match(session, match_id)
    return from_thread.run_sync(request.app.state.simulator.status, match_id)


@admin.post("/matches/{match_id}/simulator")
async def simulator_action(
    match_id: UUID, data: SimulatorInput, request: Request,
    match_status: Annotated[str, Depends(simulator_match_status)],
) -> SimulatorView:
    return await request.app.state.simulator.change(match_id, data, match_status)
