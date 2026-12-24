import asyncio
import logging
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID

from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool

from app.models.cricket import Innings, Match, MatchEvent
from app.models.intelligence import AIWork
from app.services.ai.context import (
    commentary_options, context_for, delivery_facts, innings_summary, match_summary, result_text,
)
from app.services.ai.moderation import assess, assessment_input

LOGGER = logging.getLogger(__name__)
LEASE = timedelta(seconds=75)
REMOTE_WINDOW = timedelta(minutes=2)
POLL_SECONDS = 0.35


@contextmanager
def consistent_read(factory):
    with factory() as session:
        session.connection(execution_options={"isolation_level": "REPEATABLE READ"})
        yield session


@dataclass(frozen=True)
class Claim:
    id: int
    match_id: UUID
    sequence: int | None
    message_id: int | None
    milestone: bool
    attempt: int
    fresh: bool


def claim_work(factory) -> Claim | None:
    with factory.begin() as session:
        now = session.scalar(select(func.clock_timestamp()))
        row = session.scalar(select(AIWork).where(
            AIWork.finished_at.is_(None), or_(AIWork.lease_until.is_(None), AIWork.lease_until <= now),
        ).order_by(AIWork.id).limit(1).with_for_update(skip_locked=True))
        if row is None:
            return None
        row.lease_until = now + LEASE
        row.attempts += 1
        return Claim(row.id, row.match_id, row.delivery_sequence, row.message_id,
                     row.milestone, row.attempts, row.created_at >= now - REMOTE_WINDOW)


def finish_work(factory, claim: Claim, result: dict) -> bool:
    with factory.begin() as session:
        return session.scalar(update(AIWork).where(
            AIWork.id == claim.id, AIWork.attempts == claim.attempt, AIWork.finished_at.is_(None),
        ).values(result=result, finished_at=func.clock_timestamp(), lease_until=None).returning(AIWork.id)) is not None


def prepare_delivery(factory, claim: Claim):
    with consistent_read(factory) as session:
        event = session.get(MatchEvent, (claim.match_id, claim.sequence))
        match = session.get(Match, claim.match_id)
        if event is None or match is None:
            return None
        names = {player.id: player.name for team in (match.home, match.away) for player in team.players}
        first = session.get(Innings, (claim.match_id, 1)) if event.innings_number == 2 else None
        target = first.score["runs"] + 1 if first else None
        facts = delivery_facts(event, names)
        context = context_for(session, claim.match_id) if claim.milestone else None
        official = result_text(context) if facts["phase"] == "completed" and context else None
        options = commentary_options(facts, target=target, max_balls=match.overs_limit * 6, result=official)
        variants = [{"commentary": text} for text in options]
        if context:
            # The worker can run after innings two begins. For an innings-one summary use its immutable totals
            # and only the recent events at or before the source sequence.
            if facts["sequence"] < context["sequence"]:
                tail = session.scalars(select(MatchEvent).where(
                    MatchEvent.match_id == claim.match_id, MatchEvent.kind == "delivery",
                    MatchEvent.sequence <= facts["sequence"],
                ).order_by(MatchEvent.sequence.desc()).limit(12)).all()
                context["recent"] = [delivery_facts(item, names) for item in reversed(tail)]
            innings = context["innings"][event.innings_number - 1]
            for index, variant in enumerate(variants):
                variant["innings"] = {"number": event.innings_number,
                                      "text": innings_summary(context, innings, highlights=(index == 0))}
                if facts["phase"] == "completed":
                    variant["match"] = match_summary(context, highlights=(index == 0))
        cues = {"innings": facts["innings"], "phase": facts["phase"], "legal": facts["legal"],
                "runs_off_bat": facts["bat_runs"], "extra": facts["extra"], "wicket": bool(facts["dismissal"]),
                "simulated": event.data.get("simulated", match.simulated)}
        return variants, cues


def prepare_assessment(factory, claim: Claim):
    with consistent_read(factory) as session:
        return assessment_input(session, claim.match_id, claim.message_id)


class AIWorker:
    def __init__(self, factory, intelligence, hub):
        self.factory = factory
        self.intelligence = intelligence
        self.hub = hub
        self.stopping = asyncio.Event()
        self.task: asyncio.Task | None = None

    def start(self):
        self.task = asyncio.create_task(self.run(), name="cricket-intelligence")

    async def pause(self, seconds: float):
        with suppress(TimeoutError):
            await asyncio.wait_for(self.stopping.wait(), seconds)

    async def process(self, claim: Claim):
        # After a crash, repeat the durable job locally. This avoids a second billed call for the same job.
        external = claim.attempt == 1 and claim.fresh
        if claim.message_id is not None:
            data = await run_in_threadpool(prepare_assessment, self.factory, claim)
            return await assess(self.intelligence, data, external=False) if data else None
        prepared = await run_in_threadpool(prepare_delivery, self.factory, claim)
        if prepared is None:
            return None
        variants, cues = prepared
        options = [
            " ".join([item["commentary"], item.get("innings", {}).get("text", ""), item.get("match", "")]).strip()
            for item in variants
        ]
        if external:
            text, source = await self.intelligence.select(
                "Select the most useful cricket narration", options, cues, category="commentary",
            )
        else:
            text, source = self.intelligence.local.select(options)
        return {**variants[options.index(text)], "source": source}

    async def run(self):
        while not self.stopping.is_set():
            try:
                work = await run_in_threadpool(claim_work, self.factory)
                if work is None:
                    await self.pause(POLL_SECONDS)
                    continue
                result = await self.process(work)
                if result is not None and await run_in_threadpool(finish_work, self.factory, work, result):
                    self.hub.notify(work.match_id)
            except SQLAlchemyError:
                # A missing migration, restart or transient database error must not stop the app.
                await self.pause(3)
            except Exception as error:
                # Avoid logging input, provider bodies and database parameters.
                LOGGER.warning("AI work was deferred after %s", type(error).__name__)
                await self.pause(1)

    async def shutdown(self):
        self.stopping.set()
        if self.task is None:
            return
        _, pending = await asyncio.wait([self.task], timeout=2)
        for task in pending:
            task.cancel()
        await asyncio.gather(self.task, return_exceptions=True)
