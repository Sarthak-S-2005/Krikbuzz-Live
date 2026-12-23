from typing import Annotated, Literal

from pydantic import BaseModel, Field

from app.schemas.external_cricket import Label, ProviderId, UtcDatetime

Feed = Literal["info", "scorecard", "squads", "timeline"]
Tab = Literal["info", "summary", "scorecard", "squads", "overs", "graphs", "highlights", "commentary", "statistics"]
Availability = Literal["ready", "partial", "pending", "unsupported", "unavailable", "stale"]
Number = Annotated[int, Field(strict=True, ge=0, le=100000)]
Rate = Annotated[float, Field(ge=0, le=100000, allow_inf_nan=False)]
EventText = Annotated[str, Field(min_length=1, max_length=400)]


class Person(BaseModel):
    name: Label
    id: ProviderId | None = None


class MatchInfo(BaseModel):
    toss_winner: Label | None = None
    toss_decision: Literal["bat", "bowl", "field"] | None = None
    winner: Label | None = None
    player_of_match: Person | None = None
    umpires: list[Label] = Field(default_factory=list, max_length=4)
    third_umpire: Label | None = None
    referee: Label | None = None
    fantasy_available: bool | None = None


class Batter(BaseModel):
    player: Person
    dismissal: Label | None = None
    runs: Number | None = None
    balls: Number | None = None
    fours: Number | None = None
    sixes: Number | None = None
    strike_rate: Rate | None = None


class Bowler(BaseModel):
    player: Person
    balls: Number | None = None
    maidens: Number | None = None
    runs: Number | None = None
    wickets: Number | None = None
    economy: Rate | None = None
    wides: Number | None = None
    no_balls: Number | None = None


class Extras(BaseModel):
    total: Number | None = None
    wides: Number | None = None
    no_balls: Number | None = None
    byes: Number | None = None
    leg_byes: Number | None = None
    penalty: Number | None = None


class Fall(BaseModel):
    player: Person | None = None
    runs: Number | None = None
    wickets: Number | None = None
    balls: Number | None = None


class Partnership(BaseModel):
    players: list[Person] = Field(default_factory=list, max_length=2)
    runs: Number | None = None
    balls: Number | None = None


class DetailedInnings(BaseModel):
    id: Label
    label: Label
    runs: Number | None = None
    wickets: Number | None = None
    balls: Number | None = None
    batting: list[Batter] = Field(default_factory=list, max_length=30)
    bowling: list[Bowler] = Field(default_factory=list, max_length=30)
    extras: Extras | None = None
    falls: list[Fall] = Field(default_factory=list, max_length=20)
    did_not_bat: list[Person] = Field(default_factory=list, max_length=30)
    partnerships: list[Partnership] = Field(default_factory=list, max_length=20)


class SquadMember(Person):
    role: Label | None = None
    playing: bool | None = None
    captain: bool | None = None
    keeper: bool | None = None
    substitute: bool | None = None


class Squad(BaseModel):
    team: Label
    players: list[SquadMember] = Field(max_length=40)


class Delivery(BaseModel):
    id: ProviderId
    innings: Label
    sequence: Annotated[int, Field(strict=True, ge=1, le=100000)]
    over: Annotated[int, Field(strict=True, ge=1, le=500)]
    notation: Label | None = None
    legal: bool | None = None
    runs: Number | None = None
    bat_runs: Number | None = None
    extra: Label | None = None
    wicket: bool | None = None
    boundary: Literal[4, 6] | None = None
    batter: Person | None = None
    bowler: Person | None = None
    commentary: EventText | None = None


class Over(BaseModel):
    innings: Label
    number: Annotated[int, Field(strict=True, ge=1, le=500)]
    runs: Number
    wickets: Number | None = None
    cumulative_runs: Number | None = None


class LiveContext(BaseModel):
    innings: Label | None = None
    batting_team: Label | None = None
    bowling_team: Label | None = None
    runs: Number | None = None
    wickets: Number | None = None
    balls: Number | None = None
    target: Number | None = None
    allocated_balls: Number | None = None
    current_batters: list[Batter] = Field(default_factory=list, max_length=2)
    current_bowlers: list[Bowler] = Field(default_factory=list, max_length=2)
    partnership: Partnership | None = None
    last_wicket: Fall | None = None


class DetailData(BaseModel):
    info: MatchInfo | None = None
    innings: list[DetailedInnings] = Field(default_factory=list, max_length=12)
    squads: list[Squad] = Field(default_factory=list, max_length=4)
    deliveries: list[Delivery] = Field(default_factory=list, max_length=2000)
    overs: list[Over] = Field(default_factory=list, max_length=650)
    complete_innings: list[Label] = Field(default_factory=list, max_length=12)
    live: LiveContext | None = None


class FeedSnapshot(BaseModel):
    attempted_at: UtcDatetime
    observed_at: UtcDatetime | None = None
    state: Literal["ready", "partial", "pending", "unsupported", "unavailable"]
    final: bool = False
    data: DetailData | None = None


class SectionCoverage(BaseModel):
    status: Availability
    observed_at: UtcDatetime | None = None
    finalized: bool = False


class InningsChoice(BaseModel):
    id: Label
    label: Label


class RateSummary(BaseModel):
    innings: Label
    runs: Number | None = None
    wickets: Number | None = None
    balls: Number | None = None
    run_rate: Rate | None = None
    target: Number | None = None
    runs_required: Number | None = None
    balls_remaining: Number | None = None
    required_rate: Rate | None = None


class MatchIntelligence(BaseModel):
    coverage: SectionCoverage
    info: MatchInfo | None = None
    innings: list[InningsChoice] = Field(default_factory=list)
    scorecard: DetailedInnings | None = None
    squads: list[Squad] = Field(default_factory=list)
    live: LiveContext | None = None
    rates: list[RateSummary] = Field(default_factory=list)
    overs: list[Over] = Field(default_factory=list)
    available_overs: list[int] = Field(default_factory=list)
    deliveries: list[Delivery] = Field(default_factory=list)
    has_more: bool = False
