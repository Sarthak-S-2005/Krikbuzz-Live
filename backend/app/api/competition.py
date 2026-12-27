import asyncio
from contextlib import suppress
from typing import Annotated, Literal
from uuid import UUID

from anyio import CancelScope
from fastapi import APIRouter, Depends, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.api.dependencies import FanUser, require_admin
from app.core.database import DbSession
from app.core.errors import ApiError
from app.models.competition import DemoCycle
from app.models.cricket import MatchEvent
from app.schemas.cricket import MAX_SEQUENCE, EventView, SimulatorInput, SimulatorView, StartInput
from app.services import matches, overs
from app.services.competition import BALL_INTERVAL, DEMO, DEMO_ROOM, ensure_manual, resolve_match
from app.services.live import HEARTBEAT_INTERVAL, POLL_INTERVAL, MatchHub, send
from app.services.scoring import CricketError

router = APIRouter(tags=["competition"])
BATCH = 100
Cursor = Annotated[int, Query(ge=0, le=MAX_SEQUENCE)]


class Ball(EventView):
    match_id: UUID | Literal["demo"]
    type: Literal["ball"] = "ball"
    seq: int
    innings: int
    over: int
    ball: int


class BallHistory(BaseModel):
    balls: list[Ball]


def read_balls(factory, match_id: str, since: int, through: int = MAX_SEQUENCE) -> list[Ball]:
    with factory() as session:
        query = select(MatchEvent, MatchEvent.sequence).where(MatchEvent.kind == "delivery")
        if match_id == DEMO:
            seq = DemoCycle.sequence_offset + MatchEvent.sequence
            first_cycle = (
                select(func.max(DemoCycle.sequence_offset)).where(DemoCycle.sequence_offset <= since)
                .scalar_subquery()
            )
            query = (query.with_only_columns(MatchEvent, seq).join(DemoCycle, DemoCycle.match_id == MatchEvent.match_id)
                     .where(DemoCycle.sequence_offset >= func.coalesce(first_cycle, 0),
                            DemoCycle.sequence_offset < through))
        else:
            seq = MatchEvent.sequence
            query = query.where(MatchEvent.match_id == UUID(match_id))
        rows = session.execute(query.where(seq > since, seq <= through).order_by(seq).limit(BATCH))
        return [
            Ball(**{**EventView.model_validate(event).model_dump(),
                    "match_id": DEMO if match_id == DEMO else event.match_id}, seq=sequence,
                 innings=event.innings_number, over=event.over_number, ball=event.ball_number)
            for event, sequence in rows
        ]


class BallHub(MatchHub):
    """Share only concurrent competition reads with identical room and cursor."""

    def __init__(self):
        super().__init__()
        self.pending: dict[UUID, dict[int, asyncio.Task[list[Ball]]]] = {}

    def notify(self, match_id: UUID) -> None:
        # A pre-commit query may still be running. New readers need a fresh page.
        self.pending.pop(match_id, None)
        super().notify(match_id)

    async def page(self, factory, room: UUID, match_id: str, cursor: int) -> list[Ball]:
        reads = self.pending.setdefault(room, {})
        if cursor not in reads:
            async def fetch():
                try:
                    return await run_in_threadpool(read_balls, factory, match_id, cursor)
                finally:
                    del reads[cursor]
                    if not reads and self.pending.get(room) is reads:
                        del self.pending[room]

            reads[cursor] = asyncio.create_task(fetch())
        # A disconnect cancels this subscriber only.
        return await asyncio.shield(reads[cursor])


def head(session: Session, match_id: str) -> tuple[UUID, int]:
    physical = resolve_match(session, match_id)
    match = matches.get_match(session, physical)
    offset = 0
    if match_id == DEMO:
        offset = session.scalar(select(DemoCycle.sequence_offset).where(DemoCycle.match_id == physical))
    return physical, offset + match.last_sequence


@router.get("/api/matches/demo")
def demo_detail(session: DbSession):
    match_id, seq = head(session, DEMO)
    return {"id": DEMO, "current_match_id": match_id, "seq": seq}


def ball_history(factory, match_id: str, since: int, through: int):
    yield '{"balls":['
    separator = ""
    while since < through:
        batch = read_balls(factory, match_id, since, through)
        for ball in batch:
            yield separator + ball.model_dump_json()
            separator = ","
        if len(batch) < BATCH:
            break
        since = batch[-1].seq
    yield "]}"


@router.get("/api/matches/{match_id}/balls", response_model=BallHistory)
def balls(match_id: str, session: DbSession, request: Request, since: Cursor = 0):
    _, through = head(session, match_id)
    session.rollback()
    return StreamingResponse(
        ball_history(request.app.state.session_factory, match_id, since, through),
        media_type="application/json",
    )


@router.post("/api/matches/{match_id}/predictions")
def predict(match_id: str, payload: overs.OverPick, session: DbSession, fan: FanUser):
    match = matches.get_match(session, resolve_match(session, match_id), write=True)
    result = overs.submit(session, match, fan.id, payload)
    session.commit()
    return result


@router.get("/api/matches/{match_id}/leaderboard")
def leaderboard(
    match_id: str, session: DbSession,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0, le=100000)] = 0,
):
    physical, _ = head(session, match_id)
    return overs.leaderboard(session, physical, limit, offset)


def prepare_simulation(session: Session, match_id: str, payload: SimulatorInput):
    physical = resolve_match(session, match_id)
    ensure_manual(session, physical)
    match = matches.get_match(session, physical, write=True)
    if match.status == "scheduled" and payload.action == "start":
        matches.start_match(session, match, StartInput(toss_winner_id=match.home_team_id, toss_decision="bat"))
    session.commit()
    return physical, match.status


@router.post("/api/matches/{match_id}/simulate", dependencies=[Depends(require_admin)])
async def simulate(match_id: str, session: DbSession, request: Request,
                   payload: SimulatorInput | None = None) -> SimulatorView:
    state = request.app.state
    payload = payload or SimulatorInput(action="start")
    if match_id == DEMO:
        if payload.action != "start" or not state.competition_demo.task:
            raise ApiError(409, "automatic_demo", "The demo is controlled by the automatic scorer.")
        return SimulatorView(status="running", interval=BALL_INTERVAL)
    physical, status = await run_in_threadpool(prepare_simulation, session, match_id, payload)
    state.match_hub.notify(physical)
    return await state.simulator.change(physical, payload, status)


def read_head(factory, match_id: str):
    with factory() as session:
        return head(session, match_id)


async def stream(socket: WebSocket, match_id: str, cursor: int | None):
    factory = socket.app.state.session_factory
    physical, initial = await run_in_threadpool(read_head, factory, match_id)
    if cursor is not None and cursor > initial:
        raise ApiError(422, "invalid_sequence", "The requested sequence is ahead of the match.")
    cursor = initial if cursor is None else cursor
    loop = asyncio.get_running_loop()
    last_frame = loop.time()
    room = DEMO_ROOM if match_id == DEMO else physical
    hub = socket.app.state.match_hub
    with hub.subscribe(room) as wake:
        while True:
            wake.clear()
            page = await hub.page(factory, room, match_id, cursor)
            for ball in page:
                await send(socket, ball.model_dump(mode="json"))
                cursor = ball.seq
                last_frame = loop.time()
                if ball.data.get("leaderboard_changed"):
                    await send(socket, {"type": "leaderboard", "seq": cursor, "match_id": match_id})
            if loop.time() - last_frame >= HEARTBEAT_INTERVAL:
                await send(socket, {"type": "heartbeat"})
                last_frame = loop.time()
            if len(page) < BATCH:
                with suppress(TimeoutError):
                    await asyncio.wait_for(wake.wait(), POLL_INTERVAL)


@router.websocket("/ws")
async def balls_socket(
    socket: WebSocket, match_id: Annotated[str, Query(alias="matchId", max_length=36)],
    since: Annotated[int | None, Query(ge=0, le=MAX_SEQUENCE)] = None,
):
    origin = socket.headers.get("origin")
    scheme = "https" if socket.url.scheme == "wss" else "http"
    same_origin = f"{scheme}://{socket.headers.get('host', '')}"
    if origin is not None and origin != same_origin and origin not in socket.app.state.settings.cors_origins:
        await socket.close(code=1008)
        return
    await socket.accept()
    tasks = [asyncio.create_task(stream(socket, match_id, since)), asyncio.create_task(socket.receive())]
    try:
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            task.result()
    except (ApiError, CricketError) as error:
        with suppress(WebSocketDisconnect, OSError, TimeoutError):
            await send(socket, {"type": "error", "message": str(error) if isinstance(error, CricketError) else error.detail})
            status = error.status if isinstance(error, CricketError) else error.status_code
            await socket.close(4404 if status == 404 else 4400)
    except (SQLAlchemyError, TimeoutError):
        with suppress(WebSocketDisconnect, OSError, TimeoutError):
            await socket.close(1013)
    except (WebSocketDisconnect, OSError, asyncio.CancelledError):
        pass
    finally:
        for task in tasks:
            task.cancel()
        with CancelScope(shield=True):
            await asyncio.gather(*tasks, return_exceptions=True)
