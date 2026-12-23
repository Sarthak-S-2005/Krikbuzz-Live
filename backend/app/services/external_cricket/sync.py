import asyncio
import logging
from collections.abc import Callable
from contextlib import suppress
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import case, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, sessionmaker
from starlette.concurrency import run_in_threadpool

from app.core.config import Settings
from app.models.external_cricket import ExternalFixture, ExternalSyncState
from app.schemas.external_cricket import TERMINAL, WINDOW, FixtureDetails, FixtureView, ProviderHealth, Window
from app.services.external_cricket.intelligence import enrich
from app.services.external_cricket.provider import CricketProvider, FixtureBatch, ProviderError

logger = logging.getLogger(__name__)
QUOTA_WINDOW = timedelta(hours=24)
MAX_BACKOFF = timedelta(hours=6)
LOCK_NAMESPACE = 702601


def utc_now() -> datetime:
    return datetime.now(UTC)


class CricketSync:
    def __init__(
        self, factory: sessionmaker, provider: CricketProvider, settings: Settings,
        *, clock: Callable[[], datetime] = utc_now,
    ):
        self.factory = factory
        self.provider = provider
        self.interval = timedelta(seconds=settings.cricket_sync_interval_seconds)
        self.stale_after = timedelta(seconds=settings.cricket_stale_after_seconds)
        self.allow_enrichment = settings.cricket_max_pages > 1
        self.daily_budget = settings.cricket_daily_request_budget
        self.clock = clock
        self.stop = asyncio.Event()
        self.task: asyncio.Task | None = None

    def reserve_request(self) -> None:
        if self.stop.is_set():
            raise ProviderError("sync_stopped")
        now = self.clock()
        with self.factory.begin() as session:
            session.execute(insert(ExternalSyncState).values(provider=self.provider.name).on_conflict_do_nothing())
            state = session.get(ExternalSyncState, self.provider.name, with_for_update=True)
            times = sorted(ts for ts in state.request_times if ts > (now - QUOTA_WINDOW).timestamp())
            if len(times) >= self.daily_budget:
                available_at = datetime.fromtimestamp(times[len(times) - self.daily_budget], UTC) + QUOTA_WINDOW
                raise ProviderError("budget_exhausted", retry_after=available_at - now)
            # Commit before the outbound attempt so timeouts, retries and restarts still count.
            state.request_times = [*times, now.timestamp()]

    def save_fixtures(self, session: Session, batch: FixtureBatch, now: datetime) -> dict[str, ExternalFixture]:
        fixtures = {fixture.external_id: fixture for fixture in batch.fixtures}
        existing = {
            fixture.external_id: fixture
            for fixture in session.scalars(select(ExternalFixture).where(
                ExternalFixture.provider == self.provider.name,
                ExternalFixture.external_id.in_(fixtures),
            ))
        }
        saved = {}
        for external_id, fixture in fixtures.items():
            row = existing.get(external_id)
            if row is None:
                if not fixture.window(now):
                    continue
                row = ExternalFixture(provider=self.provider.name, external_id=external_id)
                session.add(row)
            details = FixtureDetails.model_validate(fixture.model_dump()).model_dump(mode="json")
            if row.details and row.scheduled_at == fixture.scheduled_at:
                for field in ("venue", "series_id", "series_name"):
                    if details[field] is None:
                        details[field] = row.details.get(field)
                previous_teams = {team["name"].casefold(): team for team in row.details.get("teams", ())}
                if len(previous_teams) == 2:
                    for team in details["teams"]:
                        known_team = previous_teams.get(team["name"].casefold(), {})
                        for field in ("external_id", "code"):
                            if team[field] is None:
                                team[field] = known_team.get(field)
                if details["name"] == " vs ".join(team["name"] for team in details["teams"]):
                    details["name"] = row.details.get("name") or details["name"]
                if (row.status == fixture.status and details["scores"] is None
                        and details["team_scores"] == row.details.get("team_scores")):
                    details["scores"] = row.details.get("scores")
            row.status = fixture.status
            row.scheduled_at = fixture.scheduled_at
            row.completed_at = (fixture.completed_at or row.completed_at) if fixture.status in TERMINAL else None
            if fixture.status == "live":
                row.last_seen_live_at = now
            elif fixture.status not in TERMINAL:
                row.last_seen_live_at = None
            row.last_synced_at = now
            row.details = details
            saved[external_id] = row
        return saved

    def run_once(self) -> str:
        with self.factory.begin() as session:
            # A transaction-scoped lock survives across HTTP requests and releases on commit or rollback.
            if not session.scalar(select(func.pg_try_advisory_xact_lock(
                LOCK_NAMESPACE, func.hashtext(self.provider.name),
            ))):
                return "busy"
            state = session.get(ExternalSyncState, self.provider.name)
            if state and state.next_sync_at and state.next_sync_at > self.clock():
                return "not_due"
            failure = None
            try:
                batch = self.provider.fetch_fixtures(self.reserve_request)
            except ProviderError as error:
                if error.code == "sync_stopped":
                    return "stopped"
                failure = error

            now = self.clock()
            if state is None:
                state = session.get(ExternalSyncState, self.provider.name)
            if state is None:
                state = ExternalSyncState(provider=self.provider.name, consecutive_failures=0, partial=False)
                session.add(state)
            if failure is not None:
                state.error_code = failure.code
                state.consecutive_failures += 1
                retry = failure.retry_after
                if retry is None:
                    retry = min(MAX_BACKOFF, self.interval * (2 ** min(state.consecutive_failures, 8)))
                state.next_sync_at = now + max(self.interval, retry)
                return "degraded"

            saved = self.save_fixtures(session, batch, now)
            detail_error = None
            if self.allow_enrichment and self.provider.enrichment_feeds and batch.retry_after is None:
                session.flush()
                detail_error = enrich(session, self.provider, batch.fixtures, saved, now, self.reserve_request)
            state.error_code = None
            state.consecutive_failures = 0
            state.partial = batch.partial or detail_error is not None
            state.last_successful_sync_at = now
            detail_wait = detail_error.retry_after if detail_error else None
            state.next_sync_at = now + max(self.interval, batch.retry_after or timedelta(0), detail_wait or timedelta(0))
            return "partial" if state.partial else "ok"

    def start(self) -> None:
        self.task = asyncio.create_task(self.run())

    async def run(self) -> None:
        while not self.stop.is_set():
            try:
                await run_in_threadpool(self.run_once)
            except Exception as error:
                logger.warning("External cricket synchronization failed (%s).", type(error).__name__)
            with suppress(TimeoutError):
                await asyncio.wait_for(self.stop.wait(), timeout=30)

    async def shutdown(self) -> None:
        self.stop.set()
        if self.task is not None:
            await self.task

    def health(self, session: Session) -> ProviderHealth:
        state = session.get(ExternalSyncState, self.provider.name)
        if not state:
            return ProviderHealth(provider=self.provider.name, status="pending", capabilities=self.provider.capabilities)
        last_sync = state.last_successful_sync_at
        status = "degraded" if state.error_code else "partial" if state.partial else "ok" if last_sync else "pending"
        return ProviderHealth(
            provider=self.provider.name, status=status, capabilities=self.provider.capabilities,
            last_successful_sync_at=last_sync, next_sync_at=state.next_sync_at, error=state.error_code,
            stale=last_sync is None or self.clock() - last_sync >= self.stale_after,
        )

    def list_fixtures(
        self, session: Session, window: Window, limit: int, offset: int, *,
        search: str = "", format: str | None = None, ranks: dict[UUID, int] | None = None,
    ) -> list[FixtureView]:
        now = self.clock()
        fixture = ExternalFixture
        live = fixture.status == "live"
        upcoming = (fixture.status == "scheduled") & fixture.scheduled_at.between(now, now + WINDOW)
        result_bound = func.coalesce(fixture.completed_at, fixture.last_seen_live_at, fixture.scheduled_at)
        recent = fixture.status.in_(TERMINAL) & result_bound.between(now - WINDOW, now)
        filters = {"all": or_(live, upcoming, recent), "live": live, "upcoming": upcoming, "recent": recent}
        statement = select(fixture).where(fixture.provider == self.provider.name, filters[window])
        details = fixture.details
        if search := search.strip():
            teams = details["teams"]
            fields = [details[key].as_string() for key in ("name", "series_name", "venue")]
            fields.extend(teams[index][key].as_string() for index in (0, 1) for key in ("name", "code"))
            statement = statement.where(or_(*(field.icontains(search, autoescape=True) for field in fields)))
        if format is not None:
            statement = statement.where(func.lower(details["format"].as_string()) == format.lower())
        priority = [case(ranks, value=fixture.id, else_=8)] if ranks else []
        rows = session.scalars(
            statement.order_by(
                case((live, 0), (upcoming, 1), else_=2), *priority,
                case((recent, result_bound)).desc().nulls_last(), fixture.scheduled_at, fixture.id,
            ).limit(limit).offset(offset)
        )
        return [self.view(row, now) for row in rows]

    def match(self, session: Session, match_id: UUID) -> FixtureView | None:
        row = session.get(ExternalFixture, match_id)
        if row is not None and row.provider == self.provider.name:
            return self.view(row, self.clock())
        return None

    def view(self, row: ExternalFixture, now: datetime) -> FixtureView:
        return FixtureView(
            id=row.id, provider=row.provider, external_id=row.external_id, status=row.status,
            scheduled_at=row.scheduled_at, completed_at=row.completed_at, last_synced_at=row.last_synced_at,
            stale=now - row.last_synced_at >= self.stale_after, **row.details,
        )
