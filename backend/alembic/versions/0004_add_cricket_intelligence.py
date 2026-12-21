"""Add durable cricket intelligence work and results.

Revision ID: 0004
Revises: 0003
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "ai_work",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("match_id", sa.Uuid(), sa.ForeignKey("matches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("delivery_sequence", sa.BigInteger()),
        sa.Column("message_id", sa.BigInteger()),
        sa.Column("milestone", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("lease_until", sa.DateTime(timezone=True)),
        sa.Column("result", postgresql.JSONB()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.clock_timestamp()),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("reviewer_id", sa.Uuid(), sa.ForeignKey("users.id")),
        sa.Column("reviewed_at", sa.DateTime(timezone=True)),
        sa.ForeignKeyConstraint(["match_id", "delivery_sequence"], ["match_events.match_id", "match_events.sequence"],
                                ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["match_id", "message_id"], ["chat_messages.match_id", "chat_messages.id"],
                                ondelete="CASCADE"),
        sa.UniqueConstraint("match_id", "delivery_sequence", name="uq_ai_work_delivery"),
        sa.UniqueConstraint("match_id", "message_id", name="uq_ai_work_chat"),
        sa.CheckConstraint("(delivery_sequence IS NULL) <> (message_id IS NULL)", name="ck_ai_work_source"),
        sa.CheckConstraint("NOT milestone OR delivery_sequence IS NOT NULL", name="ck_ai_work_milestone"),
        sa.CheckConstraint("(result IS NULL) = (finished_at IS NULL)", name="ck_ai_work_completion"),
        sa.CheckConstraint("(reviewed_at IS NULL AND reviewer_id IS NULL) OR "
                           "(reviewed_at IS NOT NULL AND reviewer_id IS NOT NULL AND message_id IS NOT NULL "
                           "AND finished_at IS NOT NULL)", name="ck_ai_work_review"),
    )
    op.create_index("ix_ai_work_pending", "ai_work", ["id"], postgresql_where=sa.text("finished_at IS NULL"))
    op.create_index("ix_ai_work_milestones", "ai_work", ["match_id", "delivery_sequence"],
                    postgresql_where=sa.text("milestone"))
    op.create_index("ix_ai_work_flags", "ai_work", ["match_id", "id"], postgresql_where=sa.text(
        "message_id IS NOT NULL AND jsonb_array_length(result -> 'labels') > 0"
    ))
    op.execute("""
        CREATE FUNCTION enqueue_cricket_insight() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            INSERT INTO ai_work (match_id, delivery_sequence, milestone)
            VALUES (NEW.match_id, NEW.sequence, COALESCE(NEW.data ->> 'phase' IN ('innings_break', 'completed'), false))
            ON CONFLICT (match_id, delivery_sequence) DO NOTHING;
            RETURN NEW;
        END;
        $$;
    """)
    op.execute("""
        CREATE TRIGGER queue_cricket_insight AFTER INSERT ON match_events FOR EACH ROW
        WHEN (NEW.kind = 'delivery') EXECUTE FUNCTION enqueue_cricket_insight();
    """)
    op.execute("""
        CREATE FUNCTION enqueue_chat_assessment() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            INSERT INTO ai_work (match_id, message_id) VALUES (NEW.match_id, NEW.id)
            ON CONFLICT (match_id, message_id) DO NOTHING;
            RETURN NEW;
        END;
        $$;
    """)
    op.execute("""
        CREATE TRIGGER queue_chat_assessment AFTER INSERT ON chat_messages FOR EACH ROW
        EXECUTE FUNCTION enqueue_chat_assessment();
    """)


def downgrade():
    op.execute("DROP TRIGGER queue_chat_assessment ON chat_messages")
    op.execute("DROP FUNCTION enqueue_chat_assessment()")
    op.execute("DROP TRIGGER queue_cricket_insight ON match_events")
    op.execute("DROP FUNCTION enqueue_cricket_insight()")
    op.drop_table("ai_work")
