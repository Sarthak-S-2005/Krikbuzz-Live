"""Account for external AI attempts across processes and restarts."""

from alembic import op
import sqlalchemy as sa

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "ai_request_attempts",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("provider", sa.String(8), nullable=False),
        sa.Column("category", sa.String(12), nullable=False),
        sa.Column("reserved_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("provider IN ('gemini', 'groq')", name="ck_ai_attempt_provider"),
        sa.CheckConstraint("category IN ('commentary', 'qa', 'moderation')", name="ck_ai_attempt_category"),
    )
    op.create_index("ix_ai_attempt_window", "ai_request_attempts", ["provider", "reserved_at"])


def downgrade():
    op.drop_table("ai_request_attempts")
