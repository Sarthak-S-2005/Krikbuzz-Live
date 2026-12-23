from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from app.schemas.external_intelligence import DetailData, Feed
from app.schemas.external_cricket import Fixture, InningsTotal, ProviderCapabilities, Window

ReserveRequest = Callable[[], None]


class ProviderError(Exception):
    def __init__(self, code: str, *, retry_after: timedelta | None = None):
        super().__init__(code)
        self.code = code
        self.retry_after = retry_after


@dataclass(frozen=True)
class FixtureBatch:
    fixtures: tuple[Fixture, ...]
    partial: bool = False
    retry_after: timedelta | None = None

    def in_window(self, window: Window, now: datetime) -> tuple[Fixture, ...]:
        return tuple(
            fixture for fixture in self.fixtures
            if (bucket := fixture.window(now)) and (bucket == window or window == "all")
        )


class CricketProvider(ABC):
    name: str
    capabilities = ProviderCapabilities()
    enrichment_feeds: tuple[Feed, ...] = ()

    @abstractmethod
    def fetch_fixtures(self, reserve_request: ReserveRequest) -> FixtureBatch:
        """Retrieve normalized current, upcoming and recent candidates in one bounded operation."""

    @abstractmethod
    def fetch_match(self, external_id: str, reserve_request: ReserveRequest) -> Fixture:
        """Retrieve one normalized match without committing it to the cache."""

    def fetch_enrichment(self, feed: Feed, external_id: str, reserve_request: ReserveRequest) -> tuple[Fixture | None, DetailData]:
        raise ProviderError("feed_unsupported")

    def fetch_scorecard(self, external_id: str, reserve_request: ReserveRequest) -> list[InningsTotal] | None:
        if self.capabilities.scorecard == "none":
            return None
        return self.fetch_match(external_id, reserve_request).scores


class MockCricketProvider(CricketProvider):
    """Offline sample provider. It is available for explicit construction only."""

    name = "mock"
    capabilities = ProviderCapabilities(scorecard="innings_totals")

    def __init__(self, now: datetime = datetime(2026, 1, 1, tzinfo=UTC)):
        offsets = {"live": -2, "scheduled": 6, "completed": -10}
        self.fixtures = tuple(
            Fixture(
                external_id=f"mock-{status}", status=status, scheduled_at=now + timedelta(hours=hours),
                completed_at=now - timedelta(hours=6) if status == "completed" else None,
                name=f"Offline example {status}", format="T20",
                teams=({"name": "Mock Harbour", "external_id": "mock-harbour"},
                       {"name": "Mock Summit", "external_id": "mock-summit"}),
                scores=[{"label": "Mock Harbour innings 1", "runs": 120, "wickets": 4, "balls": 108}]
                if status != "scheduled" else None,
            )
            for status, hours in offsets.items()
        )

    def fetch_fixtures(self, reserve_request: ReserveRequest) -> FixtureBatch:
        return FixtureBatch(self.fixtures)

    def fetch_match(self, external_id: str, reserve_request: ReserveRequest) -> Fixture:
        for fixture in self.fixtures:
            if fixture.external_id == external_id:
                return fixture
        raise ProviderError("match_not_found")
