from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class ExternalFixture(Base):
    __tablename__ = "external_cricket_fixtures"
    __table_args__ = (
        UniqueConstraint("provider", "external_id", name="uq_external_cricket_fixture_provider_id"),
        CheckConstraint(
            "status IN ('scheduled', 'live', 'completed', 'abandoned', 'cancelled', 'postponed', 'unknown')",
            name="ck_external_cricket_fixture_status",
        ),
        Index("ix_external_cricket_fixture_window", "provider", "status", "scheduled_at"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    provider: Mapped[str] = mapped_column(String(32))
    external_id: Mapped[str] = mapped_column(String(128))
    status: Mapped[str] = mapped_column(String(12))
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_seen_live_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    details: Mapped[dict] = mapped_column(JSONB)


class ExternalSyncState(Base):
    __tablename__ = "external_cricket_sync"

    provider: Mapped[str] = mapped_column(String(32), primary_key=True)
    request_times: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")
    last_successful_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    next_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    consecutive_failures: Mapped[int] = mapped_column(default=0, server_default="0")
    error_code: Mapped[str | None] = mapped_column(String(32))
    partial: Mapped[bool] = mapped_column(default=False, server_default="false")


class ExternalMatchDetail(Base):
    __tablename__ = "external_cricket_details"
    __table_args__ = (
        CheckConstraint("feed IN ('info', 'scorecard', 'squads', 'timeline')", name="ck_external_cricket_detail_feed"),
    )

    fixture_id: Mapped[UUID] = mapped_column(ForeignKey("external_cricket_fixtures.id", ondelete="CASCADE"), primary_key=True)
    feed: Mapped[str] = mapped_column(String(12), primary_key=True)
    snapshot: Mapped[dict] = mapped_column(JSONB)
