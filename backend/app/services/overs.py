from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field
from sqlalchemy import case, func, select, update
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.models.competition import DemoCycle, OverPrediction
from app.models.cricket import Match, MatchEvent
from app.models.user import User
from app.schemas.cricket import Input

BUCKETS = ("0-5", "6-10", "11+")


class OverPick(Input):
    innings: Annotated[int, Field(strict=True, ge=1, le=2)]
    over: Annotated[int, Field(strict=True, ge=1, le=50)]
    bucket: Literal["0-5", "6-10", "11+"]


def submit(session: Session, match: Match, fan_id: UUID, pick: OverPick) -> dict:
    if pick.over > match.overs_limit:
        raise ApiError(422, "invalid_over", "Choose an over within the match limit.")
    inning = next((item for item in match.innings if item.number == pick.innings), None)
    started = session.scalar(select(MatchEvent.sequence).where(
        MatchEvent.match_id == match.id, MatchEvent.innings_number == pick.innings,
        MatchEvent.over_number == pick.over,
    ).limit(1))
    if started is not None or match.status == "completed" or (inning and inning.score["completed"]):
        raise ApiError(409, "over_locked", "Predictions close when the first delivery is scored.")
    prediction = session.get(OverPrediction, (match.id, pick.innings, pick.over, fan_id))
    if prediction and prediction.bucket != pick.bucket:
        raise ApiError(409, "prediction_exists", "You already predicted this over.")
    if prediction is None:
        session.add(OverPrediction(match_id=match.id, innings=pick.innings, over_number=pick.over,
                                   fan_id=fan_id, bucket=pick.bucket))
    return {**pick.model_dump(), "points": None}


def settle(session: Session, event: MatchEvent, *, finished: bool) -> bool:
    target = (OverPrediction.match_id == event.match_id, OverPrediction.innings == event.innings_number,
              OverPrediction.points.is_(None))
    bet_on_over = (*target, OverPrediction.over_number == event.over_number)
    runs = session.scalar(select(func.sum(MatchEvent.bat_runs + MatchEvent.extra_runs)).where(
        MatchEvent.match_id == event.match_id, MatchEvent.innings_number == event.innings_number,
        MatchEvent.over_number == event.over_number,
    ))
    bucket_index = 0 if runs <= 5 else 1 if runs <= 10 else 2
    values = {bucket: (10, 3, 0)[abs(index - bucket_index)] for index, bucket in enumerate(BUCKETS)}
    settled = session.execute(update(OverPrediction).where(*bet_on_over).values(
        points=case(values, value=OverPrediction.bucket),
    )).rowcount
    if finished:
        settled += session.execute(update(OverPrediction).where(
            *target, OverPrediction.over_number > event.over_number,
        ).values(points=0)).rowcount
    return bool(settled)


def leaderboard(session: Session, match_id: UUID | None, limit: int, offset: int) -> dict:
    scores = select(
        OverPrediction.fan_id, func.sum(OverPrediction.points).label("points"),
    ).where(OverPrediction.points.is_not(None))
    if match_id is None:
        scores = scores.join(DemoCycle, DemoCycle.match_id == OverPrediction.match_id)
    else:
        scores = scores.where(OverPrediction.match_id == match_id)
    scores = scores.group_by(OverPrediction.fan_id).subquery()
    rows = session.execute(select(
        func.row_number().over(order_by=(scores.c.points.desc(), User.id)).label("rank"),
        User.id.label("user_id"), User.name, scores.c.points,
    ).join(scores, User.id == scores.c.fan_id)
      .order_by(scores.c.points.desc(), User.id).offset(offset).limit(limit + 1)).mappings().all()
    return {"leaderboard": [dict(row) for row in rows[:limit]], "has_more": len(rows) > limit}
