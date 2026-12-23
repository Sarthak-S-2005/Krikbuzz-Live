import re
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, AwareDatetime, BaseModel, Field, StringConstraints, computed_field

Status = Literal["scheduled", "live", "completed", "abandoned", "cancelled", "postponed", "unknown"]
Window = Literal["all", "live", "upcoming", "recent"]
Phase = Literal[
    "scheduled", "toss", "live", "innings_break", "delayed", "interrupted",
    "completed", "abandoned", "cancelled", "postponed", "unknown",
]
TERMINAL = ("completed", "abandoned", "cancelled")
WINDOW = timedelta(hours=48)
ProviderId = Annotated[str, StringConstraints(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9_.:-]+$")]
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=400)]
Count = Annotated[int, Field(strict=True, ge=0, le=100000)]
UtcDatetime = Annotated[AwareDatetime, AfterValidator(lambda value: value.astimezone(UTC))]


class ExternalTeam(BaseModel):
    name: Label
    external_id: ProviderId | None = None
    code: Label | None = None


class InningsTotal(BaseModel):
    label: Label
    runs: Count
    wickets: Count
    balls: Count | None = None


class FixtureDetails(BaseModel):
    name: Label
    teams: tuple[ExternalTeam, ExternalTeam]
    format: Label | None = None
    venue: Label | None = None
    series_id: ProviderId | None = None
    series_name: Label | None = None
    status_text: Label | None = None
    result: Label | None = None
    scores: list[InningsTotal] | None = None
    team_scores: tuple[Label | None, Label | None] | None = None
    provider_updated_at: UtcDatetime | None = None


class Fixture(FixtureDetails):
    external_id: ProviderId
    status: Status
    scheduled_at: UtcDatetime
    completed_at: UtcDatetime | None = None

    @computed_field
    @property
    def phase(self) -> Phase:
        if self.status in TERMINAL or self.status == "postponed":
            return self.status
        text = (self.status_text or "").casefold()
        if self.status == "live":
            if re.search(r"\b(innings break|innings interval|between innings)\b", text):
                return "innings_break"
            if re.search(r"\b(interrupt(?:ed|ion)|rain stops play|play suspended|bad light stops play|delay(?:ed)?)\b", text):
                return "interrupted"
            return "live"
        if re.search(r"\b(delay(?:ed)?|start pushed back|awaiting inspection)\b", text):
            return "delayed"
        if re.search(r"\b(won the toss|opt(?:s|ed)? to (?:bat|bowl|field)|elect(?:s|ed)? to (?:bat|bowl|field))\b", text):
            return "toss"
        return self.status

    def window(self, now: datetime, last_seen_live_at: datetime | None = None) -> Window | None:
        if self.status == "live":
            return "live"
        if self.status == "scheduled" and now <= self.scheduled_at <= now + WINDOW:
            return "upcoming"
        if self.status in TERMINAL:
            # Without a finish time, a recent start or live observation is a lower bound.
            lower_bound = self.completed_at or last_seen_live_at or self.scheduled_at
            if now - WINDOW <= lower_bound <= now:
                return "recent"
        return None


class FixtureView(Fixture):
    id: UUID
    source: Literal["external"] = "external"
    provider: str
    last_synced_at: UtcDatetime
    stale: bool


class ProviderCapabilities(BaseModel):
    fixtures: bool = True
    live: bool = True
    upcoming: bool = True
    recent: bool = True
    match_detail: bool = True
    scorecard: Literal["none", "innings_totals"] = "none"


class ProviderHealth(BaseModel):
    provider: str | None = None
    status: Literal["disabled", "pending", "ok", "partial", "degraded"]
    capabilities: ProviderCapabilities | None = None
    last_successful_sync_at: UtcDatetime | None = None
    next_sync_at: UtcDatetime | None = None
    error: str | None = None
    stale: bool = True
