"""Add separately loaded external match detail snapshots.

Revision ID: 0007
Revises: 0006
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "external_cricket_details",
        sa.Column("fixture_id", sa.Uuid(), sa.ForeignKey("external_cricket_fixtures.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("feed", sa.String(12), primary_key=True),
        sa.Column("snapshot", postgresql.JSONB(), nullable=False),
        sa.CheckConstraint("feed IN ('info', 'scorecard', 'squads', 'timeline')", name="ck_external_cricket_detail_feed"),
    )


def downgrade():
    op.drop_table("external_cricket_details")
