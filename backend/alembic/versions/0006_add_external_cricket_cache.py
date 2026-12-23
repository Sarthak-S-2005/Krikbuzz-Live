"""Add the external cricket fixture cache and synchronization state.

Revision ID: 0006
Revises: 0005
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "external_cricket_fixtures",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("provider", sa.String(32), nullable=False),
        sa.Column("external_id", sa.String(128), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.Column("last_seen_live_at", sa.DateTime(timezone=True)),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("details", JSONB(), nullable=False),
        sa.UniqueConstraint("provider", "external_id", name="uq_external_cricket_fixture_provider_id"),
        sa.CheckConstraint(
            "status IN ('scheduled', 'live', 'completed', 'abandoned', 'cancelled', 'postponed', 'unknown')",
            name="ck_external_cricket_fixture_status",
        ),
    )
    op.create_index(
        "ix_external_cricket_fixture_window", "external_cricket_fixtures", ["provider", "status", "scheduled_at"],
    )
    op.create_table(
        "external_cricket_sync",
        sa.Column("provider", sa.String(32), primary_key=True),
        sa.Column("request_times", JSONB(), nullable=False, server_default="[]"),
        sa.Column("last_successful_sync_at", sa.DateTime(timezone=True)),
        sa.Column("next_sync_at", sa.DateTime(timezone=True)),
        sa.Column("consecutive_failures", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error_code", sa.String(32)),
        sa.Column("partial", sa.Boolean(), nullable=False, server_default="false"),
    )


def downgrade():
    op.drop_table("external_cricket_sync")
    op.drop_table("external_cricket_fixtures")

