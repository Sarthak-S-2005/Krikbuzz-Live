from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger, CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint,
    Index, String, UniqueConstraint, func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class Team(Base):
    __tablename__ = "teams"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(80))
    code: Mapped[str] = mapped_column(String(6), unique=True)
    players: Mapped[list["Player"]] = relationship(order_by="Player.position", cascade="all, delete-orphan")


class Player(Base):
    __tablename__ = "players"
    __table_args__ = (
        UniqueConstraint("team_id", "position", name="uq_players_team_position"),
        UniqueConstraint("team_id", "name", name="uq_players_team_name"),
        CheckConstraint("position BETWEEN 1 AND 11", name="ck_players_position"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    team_id: Mapped[UUID] = mapped_column(ForeignKey("teams.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(80))
    position: Mapped[int]


class Match(Base):
    __tablename__ = "matches"
    __table_args__ = (
        CheckConstraint("home_team_id <> away_team_id", name="ck_matches_distinct_teams"),
        CheckConstraint("status IN ('scheduled', 'live', 'completed')", name="ck_matches_status"),
        CheckConstraint(
            "(format = 'T20' AND overs_limit BETWEEN 1 AND 20) OR "
            "(format = 'ODI' AND overs_limit BETWEEN 1 AND 50) OR "
            "(format = 'Custom' AND overs_limit BETWEEN 1 AND 50)",
            name="ck_matches_format_overs",
        ),
        CheckConstraint(
            "(toss_winner_id IS NULL AND toss_decision IS NULL) OR "
            "(toss_winner_id IS NOT NULL AND toss_winner_id IN (home_team_id, away_team_id) "
            "AND toss_decision IS NOT NULL "
            "AND toss_decision IN ('bat', 'bowl'))",
            name="ck_matches_toss",
        ),
        CheckConstraint(
            "(status = 'scheduled' AND current_innings = 0 AND last_sequence = 0 "
            "AND toss_winner_id IS NULL) OR (status IN ('live', 'completed') "
            "AND current_innings BETWEEN 1 AND 2 AND last_sequence > 0 AND toss_winner_id IS NOT NULL)",
            name="ck_matches_progress",
        ),
        CheckConstraint(
            "(status <> 'completed' AND result IS NULL AND winner_id IS NULL) OR "
            "(status = 'completed' AND current_innings = 2 AND result IS NOT NULL "
            "AND ((result = 'tie' AND winner_id IS NULL) OR "
            "(result IN ('runs', 'wickets') AND winner_id IS NOT NULL "
            "AND winner_id IN (home_team_id, away_team_id))))",
            name="ck_matches_result",
        ),
        CheckConstraint(
            "(margin IS NULL AND (result IS NULL OR result = 'tie')) OR "
            "(margin IS NOT NULL AND margin > 0 AND result IS NOT NULL AND result IN ('runs', 'wickets'))",
            name="ck_matches_margin",
        ),
        Index("ix_matches_schedule", "scheduled_at", "id"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    home_team_id: Mapped[UUID] = mapped_column(ForeignKey("teams.id"))
    away_team_id: Mapped[UUID] = mapped_column(ForeignKey("teams.id"))
    venue: Mapped[str] = mapped_column(String(120))
    format: Mapped[str] = mapped_column(String(10))
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    overs_limit: Mapped[int]
    simulated: Mapped[bool]
    status: Mapped[str] = mapped_column(String(12), default="scheduled")
    current_innings: Mapped[int] = mapped_column(default=0)
    last_sequence: Mapped[int] = mapped_column(BigInteger, default=0)
    toss_winner_id: Mapped[UUID | None] = mapped_column(ForeignKey("teams.id"))
    toss_decision: Mapped[str | None] = mapped_column(String(4))
    winner_id: Mapped[UUID | None] = mapped_column(ForeignKey("teams.id"))
    result: Mapped[str | None] = mapped_column(String(8))
    margin: Mapped[int | None]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    home: Mapped[Team] = relationship(foreign_keys=[home_team_id])
    away: Mapped[Team] = relationship(foreign_keys=[away_team_id])
    innings: Mapped[list["Innings"]] = relationship(order_by="Innings.number", cascade="all, delete-orphan")


class Innings(Base):
    __tablename__ = "innings"
    __table_args__ = (
        CheckConstraint("number BETWEEN 1 AND 2 AND batting_team_id <> bowling_team_id", name="ck_innings_teams_number"),
    )

    match_id: Mapped[UUID] = mapped_column(ForeignKey("matches.id", ondelete="CASCADE"), primary_key=True)
    number: Mapped[int] = mapped_column(primary_key=True)
    batting_team_id: Mapped[UUID] = mapped_column(ForeignKey("teams.id"))
    bowling_team_id: Mapped[UUID] = mapped_column(ForeignKey("teams.id"))
    # Materialized scorecard and active players. Replaced atomically on each scoring event.
    score: Mapped[dict] = mapped_column(JSONB)


class MatchEvent(Base):
    __tablename__ = "match_events"
    __table_args__ = (
        ForeignKeyConstraint(["match_id", "innings_number"], ["innings.match_id", "innings.number"], ondelete="CASCADE"),
        UniqueConstraint("match_id", "submission_id", name="uq_match_events_submission"),
        CheckConstraint("sequence > 0", name="ck_match_events_sequence"),
        CheckConstraint(
            "(kind = 'state' AND submission_id IS NULL AND legal IS NULL AND striker_id IS NULL "
            "AND bowler_id IS NULL AND over_number IS NULL AND ball_number IS NULL "
            "AND bat_runs IS NULL AND extra_type IS NULL AND extra_runs IS NULL "
            "AND dismissal IS NULL AND dismissed_id IS NULL) OR "
            "(kind = 'delivery' AND submission_id IS NOT NULL AND legal IS NOT NULL "
            "AND striker_id IS NOT NULL AND bowler_id IS NOT NULL "
            "AND over_number IS NOT NULL AND over_number BETWEEN 1 AND 50 "
            "AND ball_number IS NOT NULL AND ball_number BETWEEN 1 AND 6 "
            "AND bat_runs IS NOT NULL AND bat_runs IN (0, 1, 2, 3, 4, 6) "
            "AND extra_runs IS NOT NULL AND extra_runs BETWEEN 0 AND 5 "
            "AND ((extra_type IS NULL AND extra_runs = 0 AND legal) OR "
            "(extra_type IS NOT NULL AND ((extra_type = 'wide' AND extra_runs >= 1 AND bat_runs = 0 AND NOT legal) "
            "OR (extra_type = 'no_ball' AND extra_runs = 1 AND NOT legal) OR "
            "(extra_type IN ('bye', 'leg_bye') AND extra_runs BETWEEN 1 AND 4 AND bat_runs = 0 AND legal)))) "
            "AND ((dismissal IS NULL AND dismissed_id IS NULL) OR "
            "(dismissal IN ('bowled', 'caught', 'lbw', 'stumped', 'hit_wicket', 'run_out') "
            "AND dismissal IS NOT NULL AND dismissed_id IS NOT NULL)))",
            name="ck_match_events_shape",
        ),
    )

    match_id: Mapped[UUID] = mapped_column(primary_key=True)
    sequence: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    innings_number: Mapped[int]
    kind: Mapped[str] = mapped_column(String(8))
    submission_id: Mapped[UUID | None]
    striker_id: Mapped[UUID | None] = mapped_column(ForeignKey("players.id"))
    bowler_id: Mapped[UUID | None] = mapped_column(ForeignKey("players.id"))
    over_number: Mapped[int | None]
    ball_number: Mapped[int | None]
    bat_runs: Mapped[int | None]
    extra_type: Mapped[str | None] = mapped_column(String(8))
    extra_runs: Mapped[int | None]
    dismissal: Mapped[str | None] = mapped_column(String(12))
    dismissed_id: Mapped[UUID | None] = mapped_column(ForeignKey("players.id"))
    legal: Mapped[bool | None]
    data: Mapped[dict] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
