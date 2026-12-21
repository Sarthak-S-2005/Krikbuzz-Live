"""Add predictions and match chat.

Revision ID: 0003
Revises: 0002
"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "predictions",
        sa.Column("match_id", sa.Uuid(), sa.ForeignKey("matches.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("fan_id", sa.Uuid(), sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("team_id", sa.Uuid(), sa.ForeignKey("teams.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("outcome", sa.String(9)),
        sa.Column("settled_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint(
            "(outcome IS NULL AND settled_at IS NULL) OR "
            "(outcome IS NOT NULL AND outcome IN ('correct', 'incorrect', 'void') AND settled_at IS NOT NULL)",
            name="ck_predictions_settlement",
        ),
    )
    op.create_index("ix_predictions_fan_history", "predictions", ["fan_id", "created_at", "match_id"])
    op.execute(sa.schema.CreateSequence(sa.Sequence("chat_event_sequence")))
    next_event = sa.text("nextval('chat_event_sequence')")
    op.create_table(
        "chat_messages",
        sa.Column("match_id", sa.Uuid(), sa.ForeignKey("matches.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("id", sa.BigInteger(), server_default=next_event, primary_key=True),
        sa.Column("sender_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("submission_id", sa.Uuid(), nullable=False),
        sa.Column("body", sa.String(500), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.clock_timestamp(), nullable=False),
        sa.UniqueConstraint("match_id", "sender_id", "submission_id", name="uq_chat_submission"),
        sa.CheckConstraint("char_length(body) BETWEEN 1 AND 500", name="ck_chat_body_length"),
    )
    op.create_index("ix_chat_sender_time", "chat_messages", ["match_id", "sender_id", "created_at"])
    op.create_table(
        "chat_moderation",
        sa.Column("match_id", sa.Uuid(), sa.ForeignKey("matches.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("id", sa.BigInteger(), server_default=next_event, primary_key=True),
        sa.Column("admin_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("message_id", sa.BigInteger()),
        sa.Column("fan_id", sa.Uuid(), sa.ForeignKey("users.id")),
        sa.Column("action", sa.String(6), nullable=False),
        sa.Column("reason", sa.String(300), nullable=False),
        sa.Column("muted_until", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.clock_timestamp(), nullable=False),
        sa.ForeignKeyConstraint(["match_id", "message_id"], ["chat_messages.match_id", "chat_messages.id"],
                                ondelete="CASCADE"),
        sa.CheckConstraint(
            "(action = 'remove' AND message_id IS NOT NULL AND fan_id IS NULL AND muted_until IS NULL) OR "
            "(action IN ('mute', 'unmute') AND message_id IS NULL AND fan_id IS NOT NULL AND "
            "((action = 'mute' AND muted_until IS NOT NULL) OR (action = 'unmute' AND muted_until IS NULL)))",
            name="ck_chat_moderation_action",
        ),
        sa.CheckConstraint("char_length(reason) BETWEEN 1 AND 300", name="ck_chat_moderation_reason"),
    )
    op.create_index("uq_chat_removal", "chat_moderation", ["match_id", "message_id"], unique=True,
                    postgresql_where=sa.text("action = 'remove'"))
    op.create_index("ix_chat_restriction", "chat_moderation", ["match_id", "fan_id", "id"],
                    postgresql_where=sa.text("fan_id IS NOT NULL"))


def downgrade():
    op.drop_table("chat_moderation")
    op.drop_table("chat_messages")
    op.execute(sa.schema.DropSequence(sa.Sequence("chat_event_sequence")))
    op.drop_table("predictions")
