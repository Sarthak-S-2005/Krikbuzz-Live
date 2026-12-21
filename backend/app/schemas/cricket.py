from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

TEXT_PATTERN = r"^[^\x00-\x1f\x7f]+$"
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80, pattern=TEXT_PATTERN)]
MatchFormat = Literal["T20", "ODI", "Custom"]
MatchStatus = Literal["scheduled", "live", "completed"]
Extra = Literal["wide", "no_ball", "bye", "leg_bye"]
Dismissal = Literal["bowled", "caught", "lbw", "stumped", "hit_wicket", "run_out"]
MAX_SEQUENCE = 9_007_199_254_740_991  # Largest integer represented exactly in the browser.
Sequence = Annotated[int, Field(ge=0, le=MAX_SEQUENCE)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TeamInput(Input):
    name: Name
    code: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[A-Z0-9]{2,6}$")]
    players: Annotated[list[Name], Field(min_length=2, max_length=11)]

    @model_validator(mode="after")
    def unique_players(self):
        if len({name.casefold() for name in self.players}) != len(self.players):
            raise ValueError("Player names must be unique within the lineup.")
        return self


class MatchInput(Input):
    home_team_id: UUID
    away_team_id: UUID
    venue: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120, pattern=TEXT_PATTERN)]
    format: MatchFormat
    scheduled_at: AwareDatetime
    overs_limit: Annotated[int, Field(strict=True, ge=1, le=50)]
    simulated: bool = False

    @model_validator(mode="after")
    def valid_match(self):
        if self.home_team_id == self.away_team_id:
            raise ValueError("Select two different teams.")
        if self.format == "T20" and self.overs_limit > 20:
            raise ValueError("T20 can have at most 20 overs per innings.")
        return self


class StartInput(Input):
    toss_winner_id: UUID
    toss_decision: Literal["bat", "bowl"]


class DeliveryInput(Input):
    submission_id: UUID
    expected_sequence: Sequence | None = None
    bowler_id: UUID | None = None
    bat_runs: Annotated[int, Field(strict=True, ge=0, le=6)] = 0
    extra_type: Extra | None = None
    extra_runs: Annotated[int, Field(strict=True, ge=0, le=5)] = 0
    dismissal: Dismissal | None = None
    dismissed_id: UUID | None = None
    crossed: bool = False  # On a run-out, did the batters cross on the incomplete run?

    @model_validator(mode="after")
    def valid_delivery(self):
        if self.bat_runs == 5:
            raise ValueError("Five runs off the bat are outside the supported scoring rules.")
        if self.extra_type is None and self.extra_runs:
            raise ValueError("Select an extras type for the extra runs.")
        if self.extra_type == "no_ball" and self.extra_runs != 1:
            raise ValueError("A no-ball has a one-run penalty.")
        if self.extra_type in {"wide", "bye", "leg_bye"}:
            maximum = 5 if self.extra_type == "wide" else 4
            if self.bat_runs or not 1 <= self.extra_runs <= maximum:
                raise ValueError("Check the extras count. These deliveries cannot include bat runs.")
        if self.dismissal is None and self.dismissed_id is not None:
            raise ValueError("Select a dismissal type.")
        if self.crossed and self.dismissal != "run_out":
            raise ValueError("Crossing is only recorded for a run-out.")
        return self


class SimulatorInput(Input):
    action: Literal["start", "pause", "resume", "stop"]
    interval: Annotated[float, Field(ge=0.05, le=60, allow_inf_nan=False)] = 1.25
    seed: Annotated[int, Field(ge=0, le=2**32 - 1)] | None = None


class PlayerView(BaseModel):
    id: UUID
    name: str


class TeamView(BaseModel):
    id: UUID
    name: str
    code: str
    players: list[PlayerView]


class BatterFigures(BaseModel):
    runs: int = 0
    balls: int = 0
    fours: int = 0
    sixes: int = 0
    dismissal: Dismissal | None = None


class BowlerFigures(BaseModel):
    legal_balls: int = 0
    runs: int = 0
    wickets: int = 0
    wides: int = 0
    no_balls: int = 0


class InningsScore(BaseModel):
    runs: int = 0
    wickets: int = 0
    legal_balls: int = 0
    extras: dict[Extra, int] = Field(default_factory=lambda: dict(wide=0, no_ball=0, bye=0, leg_bye=0))
    batting: dict[str, BatterFigures] = Field(default_factory=dict)
    bowling: dict[str, BowlerFigures] = Field(default_factory=dict)
    striker_id: UUID
    non_striker_id: UUID
    bowler_id: UUID
    previous_bowler_id: UUID | None = None
    over_started: bool = False
    free_hit: bool = False
    next_batter: int = 2
    completed: bool = False


class InningsView(BaseModel):
    number: int
    batting_team_id: UUID
    bowling_team_id: UUID
    runs: int
    wickets: int
    legal_balls: int
    overs: str
    run_rate: float
    extras: dict[Extra, int]
    batting: dict[str, BatterFigures]
    bowling: dict[str, BowlerFigures]
    striker_id: UUID | None
    non_striker_id: UUID | None
    bowler_id: UUID | None
    eligible_bowler_ids: list[UUID]
    free_hit: bool
    completed: bool
    target: int | None
    required_run_rate: float | None


class MatchView(BaseModel):
    id: UUID
    home: TeamView
    away: TeamView
    venue: str
    format: MatchFormat
    overs_limit: int
    scheduled_at: datetime
    simulated: bool
    status: MatchStatus
    phase: Literal["scheduled", "playing", "innings_break", "completed"]
    innings: list[InningsView]
    current_innings: int
    last_sequence: int
    toss_winner_id: UUID | None
    toss_decision: Literal["bat", "bowl"] | None
    winner_id: UUID | None
    result: Literal["runs", "wickets", "tie"] | None
    margin: int | None
    created_at: datetime
    updated_at: datetime


class EventView(BaseModel):
    match_id: UUID
    sequence: int
    innings_number: int
    kind: Literal["state", "delivery"]
    striker_id: UUID | None
    bowler_id: UUID | None
    over_number: int | None
    ball_number: int | None
    bat_runs: int | None
    extra_type: Extra | None
    extra_runs: int | None
    dismissal: Dismissal | None
    dismissed_id: UUID | None
    legal: bool | None
    data: dict
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)

    @field_validator("data")
    @classmethod
    def public_data(cls, value: dict) -> dict:
        return {key: item for key, item in value.items() if key != "input"}


class EventsPage(BaseModel):
    events: list[EventView]
    next_since: int
    has_more: bool


class Snapshot(BaseModel):
    match: MatchView
    recent_events: list[EventView]


class OverAnalytics(BaseModel):
    over: int
    total_runs: int
    legal_balls: int
    dots: int
    fours: int
    sixes: int


class InningsAnalytics(BaseModel):
    number: int
    batting_team_id: UUID
    completed: bool
    overs: list[OverAnalytics]


class MatchAnalytics(BaseModel):
    sequence: Sequence
    innings: list[InningsAnalytics]


class SimulatorView(BaseModel):
    status: Literal["stopped", "running", "paused"]
    interval: float | None = None
    error: str | None = None
