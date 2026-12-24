from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    BigInteger, CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint,
    Identity, Index, String, UniqueConstraint, func, text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class AIWork(Base):
    __tablename__ = "ai_work"
    __table_args__ = (
        ForeignKeyConstraint(["match_id", "delivery_sequence"], ["match_events.match_id", "match_events.sequence"],
                             ondelete="CASCADE"),
        ForeignKeyConstraint(["match_id", "message_id"], ["chat_messages.match_id", "chat_messages.id"],
                             ondelete="CASCADE"),
        UniqueConstraint("match_id", "delivery_sequence", name="uq_ai_work_delivery"),
        UniqueConstraint("match_id", "message_id", name="uq_ai_work_chat"),
        CheckConstraint("(delivery_sequence IS NULL) <> (message_id IS NULL)", name="ck_ai_work_source"),
        CheckConstraint("NOT milestone OR delivery_sequence IS NOT NULL", name="ck_ai_work_milestone"),
        CheckConstraint("(result IS NULL) = (finished_at IS NULL)", name="ck_ai_work_completion"),
        CheckConstraint("(reviewed_at IS NULL AND reviewer_id IS NULL) OR "
                        "(reviewed_at IS NOT NULL AND reviewer_id IS NOT NULL AND message_id IS NOT NULL "
                        "AND finished_at IS NOT NULL)", name="ck_ai_work_review"),
        Index("ix_ai_work_pending", "id", postgresql_where=text("finished_at IS NULL")),
        Index("ix_ai_work_milestones", "match_id", "delivery_sequence", postgresql_where=text("milestone")),
        Index("ix_ai_work_flags", "match_id", "id", postgresql_where=text(
            "message_id IS NOT NULL AND jsonb_array_length(result -> 'labels') > 0"
        )),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    match_id: Mapped[UUID] = mapped_column(ForeignKey("matches.id", ondelete="CASCADE"))
    delivery_sequence: Mapped[int | None] = mapped_column(BigInteger)
    message_id: Mapped[int | None] = mapped_column(BigInteger)
    milestone: Mapped[bool] = mapped_column(server_default=text("false"))
    attempts: Mapped[int] = mapped_column(server_default=text("0"))
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    result: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.clock_timestamp())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reviewer_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AIRequestAttempt(Base):
    __tablename__ = "ai_request_attempts"
    __table_args__ = (
        CheckConstraint("provider IN ('gemini', 'groq')", name="ck_ai_attempt_provider"),
        CheckConstraint("category IN ('commentary', 'qa', 'moderation')", name="ck_ai_attempt_category"),
        Index("ix_ai_attempt_window", "provider", "reserved_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    provider: Mapped[str] = mapped_column(String(8))
    category: Mapped[str] = mapped_column(String(12))
    reserved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
