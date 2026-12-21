import asyncio
import logging
from contextlib import suppress
from dataclasses import dataclass, field
from random import Random
from uuid import UUID

from sqlalchemy.orm import sessionmaker
from starlette.concurrency import run_in_threadpool

from app.schemas.cricket import SimulatorInput, SimulatorView
from app.services.live import MatchHub
from app.services.matches import get_match, simulate_step
from app.services.scoring import CricketError

logger = logging.getLogger(__name__)


@dataclass
class Simulation:
    interval: float
    rng: Random
    task: asyncio.Task | None = None
    status: str = "running"
    wake: asyncio.Event = field(default_factory=asyncio.Event)
    step: asyncio.Lock = field(default_factory=asyncio.Lock)
    error: str | None = None


class MatchSimulator:
    def __init__(self, factory: sessionmaker, hub: MatchHub):
        self.factory = factory
        self.hub = hub
        self.entries: dict[UUID, Simulation] = {}
        self.control = asyncio.Lock()
        self.closing = False

    def advance(self, match_id: UUID, rng: Random) -> tuple[bool, bool]:
        with self.factory.begin() as session:
            match = get_match(session, match_id, write=True)
            event = simulate_step(session, match, rng)
            return event is not None, match.status == "completed" or event is None

    async def run(self, match_id: UUID, entry: Simulation):
        try:
            while entry.status != "stopped":
                entry.wake.clear()
                if entry.status == "paused":
                    await entry.wake.wait()
                    continue
                with suppress(TimeoutError):
                    await asyncio.wait_for(entry.wake.wait(), entry.interval)
                    continue
                async with entry.step:
                    if entry.status != "running":
                        continue
                    changed, complete = await run_in_threadpool(self.advance, match_id, entry.rng)
                    if changed:
                        self.hub.notify(match_id)
                    if complete:
                        break
        except Exception as exc:
            logger.error("Simulator for match %s stopped after %s", match_id, type(exc).__name__)
            entry.error = "The simulator stopped because the match could not be updated."
        finally:
            entry.status = "stopped"
            if entry.error is None:
                self.entries.pop(match_id, None)

    def status(self, match_id: UUID) -> SimulatorView:
        entry = self.entries.get(match_id)
        if entry is None:
            return SimulatorView(status="stopped")
        return SimulatorView(status=entry.status, interval=entry.interval, error=entry.error)

    async def change(self, match_id: UUID, data: SimulatorInput, match_status: str) -> SimulatorView:
        async with self.control:
            if self.closing:
                raise CricketError("The simulator is shutting down.")
            entry = self.entries.get(match_id)
            if data.action == "start":
                if match_status != "live" or (entry and entry.status != "stopped"):
                    raise CricketError("Start a live match with no active simulator.")
                entry = Simulation(data.interval, Random(data.seed))
                self.entries[match_id] = entry
                entry.task = asyncio.create_task(self.run(match_id, entry))
            elif data.action == "stop":
                if entry:
                    entry.status = "stopped"
                    entry.wake.set()
                    await entry.task
                    self.entries.pop(match_id, None)
            elif data.action == "pause":
                if entry is None or entry.status != "running":
                    raise CricketError("Only a running simulator can be paused.")
                entry.status = "paused"
                entry.wake.set()
                async with entry.step:
                    pass  # Let an in-flight commit finish before acknowledging pause.
            else:
                if entry is None or entry.status != "paused" or match_status != "live":
                    raise CricketError("Only a paused simulator on a live match can be resumed.")
                entry.status = "running"
                entry.wake.set()
            return self.status(match_id)

    async def shutdown(self):
        async with self.control:
            self.closing = True
            for entry in self.entries.values():
                entry.status = "stopped"
                entry.wake.set()
            await asyncio.gather(*(entry.task for entry in self.entries.values()))
            self.entries.clear()
