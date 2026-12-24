from uuid import UUID

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class DemoCycle(Base):
    __tablename__ = "demo_cycles"
    __table_args__ = (CheckConstraint("sequence_offset >= 0", name="ck_demo_cycles_offset"),)

    sequence_offset: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    match_id: Mapped[UUID] = mapped_column(ForeignKey("matches.id"), unique=True)


class OverPrediction(Base):
    __tablename__ = "over_predictions"
    __table_args__ = (
        CheckConstraint("innings BETWEEN 1 AND 2 AND over_number BETWEEN 1 AND 50",
                        name="ck_over_predictions_target"),
        CheckConstraint("bucket IN ('0-5', '6-10', '11+') AND (points IS NULL OR points IN (0, 3, 10))",
                        name="ck_over_predictions_score"),
    )

    match_id: Mapped[UUID] = mapped_column(ForeignKey("matches.id", ondelete="CASCADE"), primary_key=True)
    innings: Mapped[int] = mapped_column(primary_key=True)
    over_number: Mapped[int] = mapped_column(primary_key=True)
    fan_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    bucket: Mapped[str] = mapped_column(String(4))
    points: Mapped[int | None]
