import asyncio
import logging
from contextlib import suppress
from datetime import timedelta
from random import Random
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.core.errors import ApiError
from app.demo import DEMO_TEAMS
from app.models.competition import DemoCycle
from app.models.cricket import Match, MatchEvent, Team
from app.schemas.cricket import MatchInput, StartInput
from app.services import matches

LOGGER = logging.getLogger(__name__)
DEMO = "demo"
DEMO_ROOM = UUID("4c765467-c4b0-492a-b72d-a250077185a5")
DEMO_LOCK = 67281043
BALL_INTERVAL = 2.0
DEMO_CODES = ("KLDH", "KLDS")


def active_cycle_query():
    return select(DemoCycle).order_by(DemoCycle.sequence_offset.desc()).limit(1)


def demo_current(connection) -> bool:
    latest = (select(MatchEvent.created_at).select_from(DemoCycle).join(Match, Match.id == DemoCycle.match_id)
              .join(MatchEvent, (MatchEvent.match_id == Match.id) & (MatchEvent.sequence == Match.last_sequence))
              .order_by(DemoCycle.sequence_offset.desc()).limit(1))
    return bool(connection.scalar(select(latest.scalar_subquery() >= func.clock_timestamp() - timedelta(seconds=10))))


def resolve_match(session: Session, public_id: str) -> UUID:
    if public_id == DEMO:
        active = session.scalar(active_cycle_query())
        if active is None:
            raise ApiError(404, "match_not_found", "The demo is starting. Try again shortly.")
        return active.match_id
    try:
        return UUID(public_id)
    except ValueError:
        raise ApiError(422, "invalid_match_id", "Enter a valid match ID.") from None


def chat_room(session: Session, public_id: str) -> UUID:
    if public_id != DEMO:
        return resolve_match(session, public_id)
    room = session.scalar(select(DemoCycle.match_id).order_by(DemoCycle.sequence_offset).limit(1))
    if room is None:
        raise ApiError(404, "match_not_found", "The demo is starting. Try again shortly.")
    return room


def ensure_manual(session: Session, match_id: UUID) -> None:
    if session.scalar(select(DemoCycle.match_id).where(DemoCycle.match_id == match_id)):
        raise ApiError(409, "automatic_demo", "The competition demo is scored automatically.")


def demo_tick(session: Session, rng: Random) -> UUID | None:
    if not session.scalar(select(func.pg_try_advisory_xact_lock(DEMO_LOCK))):
        return None
    cycle = session.scalar(active_cycle_query())
    now = session.scalar(select(func.clock_timestamp()))
    match = None
    offset = 0
    if cycle:
        match = matches.get_match(session, cycle.match_id, write=True)
        last = session.get(MatchEvent, (match.id, match.last_sequence))
        if (now - last.created_at).total_seconds() < BALL_INTERVAL:
            return None
        offset = cycle.sequence_offset + match.last_sequence
    if match is None or match.status == "completed":
        teams = [session.scalar(select(Team.id).where(Team.code == code)) for code in DEMO_CODES]
        for index, (code, template) in enumerate(zip(DEMO_CODES, DEMO_TEAMS, strict=True)):
            if teams[index] is None:
                teams[index] = matches.create_team(
                    session, template.model_copy(update={"code": code})
                ).id
        view = matches.create_match(session, MatchInput(
            home_team_id=teams[0], away_team_id=teams[1], venue="Competition Demo Ground",
            format="Custom", overs_limit=2, scheduled_at=now, simulated=True,
        ))
        match = matches.get_match(session, view.id, write=True)
        session.add(DemoCycle(sequence_offset=offset, match_id=match.id))
        matches.start_match(session, match, StartInput(toss_winner_id=match.home_team_id, toss_decision="bat"))
    if matches.phase(match) == "innings_break":
        matches.next_innings(session, match)
    matches.simulate_step(session, match, rng)
    return match.id


class CompetitionDemo:
    def __init__(self, factory, hub):
        self.factory = factory
        self.hub = hub
        self.rng = Random()
        self.stop = asyncio.Event()
        self.task = None

    def tick(self):
        with self.factory.begin() as session:
            return demo_tick(session, self.rng)

    async def run(self):
        delay = 0.25
        while not self.stop.is_set():
            try:
                match_id = await run_in_threadpool(self.tick)
                if match_id:
                    self.hub.notify(match_id)
                    self.hub.notify(DEMO_ROOM)
                delay = 0.25
            except SQLAlchemyError as error:
                if delay == 0.25:
                    LOGGER.warning("Competition demo database temporarily unavailable (%s)", type(error).__name__)
                delay = min(delay * 2, BALL_INTERVAL)
            with suppress(TimeoutError):
                await asyncio.wait_for(self.stop.wait(), delay)

    def start(self):
        self.task = asyncio.create_task(self.run())

    async def shutdown(self):
        self.stop.set()
        if self.task:
            await self.task
