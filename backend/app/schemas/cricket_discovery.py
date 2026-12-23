from typing import Generic, Literal, TypeVar
from uuid import UUID

from pydantic import BaseModel

from app.schemas.external_cricket import ExternalTeam, Phase, ProviderHealth, Status, UtcDatetime

Category = Literal["international", "franchise", "domestic", "women", "associate", "youth", "other"]
Level = Literal["international", "domestic", "franchise", "development", "unknown"]
DiscoveryWindow = Literal["all", "live", "today", "upcoming", "recent"]
SeriesState = Literal["current", "upcoming", "recent"]
CATALOG_LIMIT = 1500


class DiscoveryMatch(BaseModel):
    id: UUID
    provider: str
    name: str
    teams: tuple[ExternalTeam, ExternalTeam]
    team_ids: tuple[UUID, UUID]
    series_id: UUID | None
    series_name: str | None
    category: Category
    level: Level
    priority: int
    countries: tuple[str, ...]
    india: bool
    fixture_label: str | None
    format: str | None
    venue: str | None
    status: Status
    phase: Phase
    status_text: str | None
    result: str | None
    scheduled_at: UtcDatetime
    result_at: UtcDatetime | None
    last_synced_at: UtcDatetime
    stale: bool
    team_scores: tuple[str | None, str | None] | None


class EntityLink(BaseModel):
    id: UUID
    name: str
    category: Category
    india: bool
    country: str | None = None
    code: str | None = None


class SeriesSummary(EntityLink):
    priority: int
    season: str | None
    states: tuple[SeriesState, ...]
    countries: tuple[str, ...]
    fixture_count: int
    starts_at: UtcDatetime
    ends_at: UtcDatetime
    last_synced_at: UtcDatetime
    external_ids: tuple[str, ...]
    provider: str


class TeamSummary(EntityLink):
    fixture_count: int
    formats: tuple[str, ...]
    last_synced_at: UtcDatetime
    external_ids: tuple[str, ...]
    provider: str


class SeriesDetail(SeriesSummary):
    teams: list[EntityLink]
    venues: list[str]


class TeamDetail(TeamSummary):
    series: list[EntityLink]


class DiscoveryHealth(BaseModel):
    health: ProviderHealth
    truncated: bool = False


T = TypeVar("T")


class DiscoveryPage(DiscoveryHealth, Generic[T]):
    items: list[T]
    has_more: bool


class DiscoveryOptions(BaseModel):
    series: list[EntityLink]
    teams: list[EntityLink]
    countries: list[str]


class IndiaOverview(DiscoveryHealth):
    matches: dict[str, list[DiscoveryMatch]]
    series: dict[str, list[EntityLink]]
    teams: list[EntityLink]


class Navigation(DiscoveryHealth):
    ticker: list[DiscoveryMatch]
    series: dict[str, list[EntityLink]]
    teams: dict[str, list[EntityLink]]
