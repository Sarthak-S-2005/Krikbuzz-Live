"""Add persistent demo cycles and over predictions."""

from alembic import op
import sqlalchemy as sa

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "demo_cycles",
        sa.Column("sequence_offset", sa.BigInteger(), primary_key=True, autoincrement=False),
        sa.Column("match_id", sa.Uuid(), sa.ForeignKey("matches.id"), nullable=False, unique=True),
        sa.CheckConstraint("sequence_offset >= 0", name="ck_demo_cycles_offset"),
    )
    op.create_table(
        "over_predictions",
        sa.Column("match_id", sa.Uuid(), sa.ForeignKey("matches.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("innings", sa.Integer(), primary_key=True),
        sa.Column("over_number", sa.Integer(), primary_key=True),
        sa.Column("fan_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("bucket", sa.String(4), nullable=False),
        sa.Column("points", sa.Integer()),
        sa.CheckConstraint("innings BETWEEN 1 AND 2 AND over_number BETWEEN 1 AND 50",
                           name="ck_over_predictions_target"),
        sa.CheckConstraint("bucket IN ('0-5', '6-10', '11+') AND (points IS NULL OR points IN (0, 3, 10))",
                           name="ck_over_predictions_score"),
    )


def downgrade():
    op.drop_table("over_predictions")
    op.drop_table("demo_cycles")
