"""Create cricket match tables

Revision ID: 0002
Revises: 0001
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "teams",
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('name', sa.String(length=80), nullable=False),
        sa.Column('code', sa.String(length=6), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('code'),
    )
    op.create_table(
        "matches",
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('home_team_id', sa.Uuid(), nullable=False),
        sa.Column('away_team_id', sa.Uuid(), nullable=False),
        sa.Column('venue', sa.String(length=120), nullable=False),
        sa.Column('format', sa.String(length=10), nullable=False),
        sa.Column('scheduled_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('overs_limit', sa.Integer(), nullable=False),
        sa.Column('simulated', sa.Boolean(), nullable=False),
        sa.Column('status', sa.String(length=12), nullable=False),
        sa.Column('current_innings', sa.Integer(), nullable=False),
        sa.Column('last_sequence', sa.BigInteger(), nullable=False),
        sa.Column('toss_winner_id', sa.Uuid(), nullable=True),
        sa.Column('toss_decision', sa.String(length=4), nullable=True),
        sa.Column('winner_id', sa.Uuid(), nullable=True),
        sa.Column('result', sa.String(length=8), nullable=True),
        sa.Column('margin', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint(
            "(format = 'T20' AND overs_limit BETWEEN 1 AND 20) OR (format = 'ODI' AND overs_limit BETWEEN "
            "1 AND 50) OR (format = 'Custom' AND overs_limit BETWEEN 1 AND 50)",
            name="ck_matches_format_overs",
        ),
        sa.CheckConstraint(
            "(margin IS NULL AND (result IS NULL OR result = 'tie')) OR (margin IS NOT NULL AND margin > 0 "
            "AND result IS NOT NULL AND result IN ('runs', 'wickets'))",
            name="ck_matches_margin",
        ),
        sa.CheckConstraint(
            "(status <> 'completed' AND result IS NULL AND winner_id IS NULL) OR (status = 'completed' AND "
            "current_innings = 2 AND result IS NOT NULL AND ((result = 'tie' AND winner_id IS NULL) OR "
            "(result IN ('runs', 'wickets') AND winner_id IS NOT NULL AND winner_id IN (home_team_id, "
            "away_team_id))))",
            name="ck_matches_result",
        ),
        sa.CheckConstraint(
            "(status = 'scheduled' AND current_innings = 0 AND last_sequence = 0 AND toss_winner_id IS "
            "NULL) OR (status IN ('live', 'completed') AND current_innings BETWEEN 1 AND 2 AND "
            "last_sequence > 0 AND toss_winner_id IS NOT NULL)",
            name="ck_matches_progress",
        ),
        sa.CheckConstraint(
            "(toss_winner_id IS NULL AND toss_decision IS NULL) OR (toss_winner_id IS NOT NULL AND "
            "toss_winner_id IN (home_team_id, away_team_id) AND toss_decision IS NOT NULL AND "
            "toss_decision IN ('bat', 'bowl'))",
            name="ck_matches_toss",
        ),
        sa.CheckConstraint("status IN ('scheduled', 'live', 'completed')", name='ck_matches_status'),
        sa.CheckConstraint('home_team_id <> away_team_id', name='ck_matches_distinct_teams'),
        sa.ForeignKeyConstraint(['away_team_id'], ['teams.id']),
        sa.ForeignKeyConstraint(['home_team_id'], ['teams.id']),
        sa.ForeignKeyConstraint(['toss_winner_id'], ['teams.id']),
        sa.ForeignKeyConstraint(['winner_id'], ['teams.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_matches_schedule', 'matches', ['scheduled_at', 'id'], unique=False)
    op.create_table(
        "players",
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('team_id', sa.Uuid(), nullable=False),
        sa.Column('name', sa.String(length=80), nullable=False),
        sa.Column('position', sa.Integer(), nullable=False),
        sa.CheckConstraint('position BETWEEN 1 AND 11', name='ck_players_position'),
        sa.ForeignKeyConstraint(['team_id'], ['teams.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('team_id', 'name', name='uq_players_team_name'),
        sa.UniqueConstraint('team_id', 'position', name='uq_players_team_position'),
    )
    op.create_table(
        "innings",
        sa.Column('match_id', sa.Uuid(), nullable=False),
        sa.Column('number', sa.Integer(), nullable=False),
        sa.Column('batting_team_id', sa.Uuid(), nullable=False),
        sa.Column('bowling_team_id', sa.Uuid(), nullable=False),
        sa.Column('score', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.CheckConstraint('number BETWEEN 1 AND 2 AND batting_team_id <> bowling_team_id', name='ck_innings_teams_number'),
        sa.ForeignKeyConstraint(['batting_team_id'], ['teams.id']),
        sa.ForeignKeyConstraint(['bowling_team_id'], ['teams.id']),
        sa.ForeignKeyConstraint(['match_id'], ['matches.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('match_id', 'number'),
    )
    op.create_table(
        "match_events",
        sa.Column('match_id', sa.Uuid(), nullable=False),
        sa.Column('sequence', sa.BigInteger(), nullable=False),
        sa.Column('innings_number', sa.Integer(), nullable=False),
        sa.Column('kind', sa.String(length=8), nullable=False),
        sa.Column('submission_id', sa.Uuid(), nullable=True),
        sa.Column('striker_id', sa.Uuid(), nullable=True),
        sa.Column('bowler_id', sa.Uuid(), nullable=True),
        sa.Column('over_number', sa.Integer(), nullable=True),
        sa.Column('ball_number', sa.Integer(), nullable=True),
        sa.Column('bat_runs', sa.Integer(), nullable=True),
        sa.Column('extra_type', sa.String(length=8), nullable=True),
        sa.Column('extra_runs', sa.Integer(), nullable=True),
        sa.Column('dismissal', sa.String(length=12), nullable=True),
        sa.Column('dismissed_id', sa.Uuid(), nullable=True),
        sa.Column('legal', sa.Boolean(), nullable=True),
        sa.Column('data', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint(
            "(kind = 'state' AND submission_id IS NULL AND legal IS NULL AND striker_id IS NULL AND "
            "bowler_id IS NULL AND over_number IS NULL AND ball_number IS NULL AND bat_runs IS NULL AND "
            "extra_type IS NULL AND extra_runs IS NULL AND dismissal IS NULL AND dismissed_id IS NULL) OR "
            "(kind = 'delivery' AND submission_id IS NOT NULL AND legal IS NOT NULL AND striker_id IS NOT "
            "NULL AND bowler_id IS NOT NULL AND over_number IS NOT NULL AND over_number BETWEEN 1 AND 50 "
            "AND ball_number IS NOT NULL AND ball_number BETWEEN 1 AND 6 AND bat_runs IS NOT NULL AND "
            "bat_runs IN (0, 1, 2, 3, 4, 6) AND extra_runs IS NOT NULL AND extra_runs BETWEEN 0 AND 5 AND "
            "((extra_type IS NULL AND extra_runs = 0 AND legal) OR (extra_type IS NOT NULL AND "
            "((extra_type = 'wide' AND extra_runs >= 1 AND bat_runs = 0 AND NOT legal) OR (extra_type = "
            "'no_ball' AND extra_runs = 1 AND NOT legal) OR (extra_type IN ('bye', 'leg_bye') AND "
            "extra_runs BETWEEN 1 AND 4 AND bat_runs = 0 AND legal)))) AND ((dismissal IS NULL AND "
            "dismissed_id IS NULL) OR (dismissal IN ('bowled', 'caught', 'lbw', 'stumped', 'hit_wicket', "
            "'run_out') AND dismissal IS NOT NULL AND dismissed_id IS NOT NULL)))",
            name="ck_match_events_shape",
        ),
        sa.CheckConstraint('sequence > 0', name='ck_match_events_sequence'),
        sa.ForeignKeyConstraint(['bowler_id'], ['players.id']),
        sa.ForeignKeyConstraint(['dismissed_id'], ['players.id']),
        sa.ForeignKeyConstraint(['match_id', 'innings_number'], ['innings.match_id', 'innings.number'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['striker_id'], ['players.id']),
        sa.PrimaryKeyConstraint('match_id', 'sequence'),
        sa.UniqueConstraint('match_id', 'submission_id', name='uq_match_events_submission'),
    )


def downgrade() -> None:
    op.drop_table('match_events')
    op.drop_table('innings')
    op.drop_table('players')
    op.drop_index('ix_matches_schedule', table_name='matches')
    op.drop_table('matches')
    op.drop_table('teams')
