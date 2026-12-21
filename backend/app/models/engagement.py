from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    BigInteger, CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint,
    Index, Sequence, String, UniqueConstraint, func, text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class MatchFavorite(Base):
    __tablename__ = "match_favorites"

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    match_id: Mapped[UUID] = mapped_column(ForeignKey("matches.id", ondelete="CASCADE"), primary_key=True, index=True)
    saved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Prediction(Base):
    __tablename__ = "predictions"
    __table_args__ = (
        Index("ix_predictions_fan_history", "fan_id", "created_at", "match_id"),
        CheckConstraint(
            "(outcome IS NULL AND settled_at IS NULL) OR "
            "(outcome IS NOT NULL AND outcome IN ('correct', 'incorrect', 'void') AND settled_at IS NOT NULL)",
            name="ck_predictions_settlement",
        ),
    )

    match_id: Mapped[UUID] = mapped_column(ForeignKey("matches.id", ondelete="CASCADE"), primary_key=True)
    fan_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    team_id: Mapped[UUID] = mapped_column(ForeignKey("teams.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    outcome: Mapped[str | None] = mapped_column(String(9))
    settled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


chat_sequence = Sequence("chat_event_sequence", metadata=Base.metadata)


class ChatMessage(Base):
    __tablename__ = "chat_messages"
    __table_args__ = (
        UniqueConstraint("match_id", "sender_id", "submission_id", name="uq_chat_submission"),
        Index("ix_chat_sender_time", "match_id", "sender_id", "created_at"),
        CheckConstraint("char_length(body) BETWEEN 1 AND 500", name="ck_chat_body_length"),
    )

    match_id: Mapped[UUID] = mapped_column(ForeignKey("matches.id", ondelete="CASCADE"), primary_key=True)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, server_default=chat_sequence.next_value())
    sender_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    submission_id: Mapped[UUID]
    body: Mapped[str] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.clock_timestamp())


class ChatModeration(Base):
    __tablename__ = "chat_moderation"
    __table_args__ = (
        ForeignKeyConstraint(["match_id", "message_id"], ["chat_messages.match_id", "chat_messages.id"],
                             ondelete="CASCADE"),
        Index("uq_chat_removal", "match_id", "message_id", unique=True, postgresql_where=text("action = 'remove'")),
        Index("ix_chat_restriction", "match_id", "fan_id", "id", postgresql_where=text("fan_id IS NOT NULL")),
        CheckConstraint(
            "(action = 'remove' AND message_id IS NOT NULL AND fan_id IS NULL AND muted_until IS NULL) OR "
            "(action IN ('mute', 'unmute') AND message_id IS NULL AND fan_id IS NOT NULL AND "
            "((action = 'mute' AND muted_until IS NOT NULL) OR (action = 'unmute' AND muted_until IS NULL)))",
            name="ck_chat_moderation_action",
        ),
        CheckConstraint("char_length(reason) BETWEEN 1 AND 300", name="ck_chat_moderation_reason"),
    )

    match_id: Mapped[UUID] = mapped_column(ForeignKey("matches.id", ondelete="CASCADE"), primary_key=True)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, server_default=chat_sequence.next_value())
    admin_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    message_id: Mapped[int | None] = mapped_column(BigInteger)
    fan_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(6))
    reason: Mapped[str] = mapped_column(String(300))
    muted_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.clock_timestamp())
