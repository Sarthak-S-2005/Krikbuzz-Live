from uuid import UUID

from fastapi import APIRouter, Query
from sqlalchemy import and_, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import selectinload

from app.api.dependencies import FanUser
from app.core.database import DbSession
from app.core.errors import ApiError
from app.models.cricket import Match, MatchEvent
from app.models.engagement import Prediction
from app.models.user import Role, User
from app.schemas.engagement import PredictionInput
from app.services.matches import get_match
from app.services.predictions import POINTS_PER_WIN, prediction_deadline, prediction_view

router = APIRouter(prefix="/api")
PAGE_SIZE = 20
ACTUAL_START = and_(MatchEvent.match_id == Match.id, MatchEvent.sequence == 1)


@router.get("/predictions/upcoming")
def upcoming(session: DbSession, offset: int = Query(0, ge=0, le=100_000)):
    matches = session.scalars(
        select(Match).where(Match.status == "scheduled", Match.scheduled_at > func.clock_timestamp())
        .options(selectinload(Match.home), selectinload(Match.away))
        .order_by(Match.scheduled_at, Match.id).offset(offset).limit(PAGE_SIZE + 1)
    ).all()
    return {"items": [
        {"id": match.id, "match": f"{match.home.name} vs {match.away.name}", "deadline": match.scheduled_at}
        for match in matches[:PAGE_SIZE]
    ], "has_more": len(matches) > PAGE_SIZE}


@router.get("/matches/{match_id}/prediction")
def current_prediction(match_id: UUID, fan: FanUser, session: DbSession):
    match = get_match(session, match_id)
    now = session.scalar(select(func.clock_timestamp()))
    started = session.get(MatchEvent, (match_id, 1))
    actual_start = started.created_at if started else None
    prediction = session.get(Prediction, (match_id, fan.id))
    return {
        "open": match.status == "scheduled" and now < match.scheduled_at,
        "deadline": prediction_deadline(match, actual_start),
        "prediction": prediction_view(prediction, match, now, actual_start) if prediction else None,
    }


@router.post("/matches/{match_id}/prediction")
def submit_prediction(match_id: UUID, data: PredictionInput, fan: FanUser, session: DbSession):
    match = get_match(session, match_id, write=True)
    now = session.scalar(select(func.clock_timestamp()))
    if match.status != "scheduled" or now >= match.scheduled_at:
        raise ApiError(409, "predictions_locked", "Predictions are closed for this match.")
    if data.team_id not in (match.home_team_id, match.away_team_id):
        raise ApiError(422, "invalid_prediction_team", "Choose one of the two teams playing this match.")

    statement = insert(Prediction).values(
        match_id=match_id, fan_id=fan.id, team_id=data.team_id, created_at=now, updated_at=now,
    )
    prediction = session.scalar(statement.on_conflict_do_update(
        index_elements=[Prediction.match_id, Prediction.fan_id],
        set_={"team_id": data.team_id, "updated_at": now},
        where=Prediction.team_id != data.team_id,
    ).returning(Prediction))
    if prediction is None:
        prediction = session.get(Prediction, (match_id, fan.id))
    result = prediction_view(prediction, match, now, None)
    session.commit()
    return {"open": True, "deadline": match.scheduled_at, "prediction": result}


@router.get("/predictions/history")
def history(fan: FanUser, session: DbSession, offset: int = Query(0, ge=0, le=100_000)):
    now = session.scalar(select(func.clock_timestamp()))
    rows = session.execute(
        select(Prediction, Match, MatchEvent.created_at).join(Match, Match.id == Prediction.match_id)
        .outerjoin(MatchEvent, ACTUAL_START).where(Prediction.fan_id == fan.id)
        .options(selectinload(Match.home), selectinload(Match.away))
        .order_by(Prediction.created_at.desc(), Prediction.match_id).offset(offset).limit(PAGE_SIZE + 1)
    ).all()
    return {"items": [
        prediction_view(prediction, match, now, actual_start) for prediction, match, actual_start in rows[:PAGE_SIZE]
    ], "has_more": len(rows) > PAGE_SIZE}


def ranked_fans():
    correct = func.count().filter(Prediction.outcome == "correct")
    incorrect = func.count().filter(Prediction.outcome == "incorrect")
    return select(
        func.row_number().over(order_by=(correct.desc(), incorrect, User.id)).label("rank"),
        User.id, User.name, (correct * POINTS_PER_WIN).label("points"),
        correct.label("correct"), incorrect.label("incorrect"),
        func.count(Prediction.outcome).label("settled"),
    ).join(Prediction, Prediction.fan_id == User.id).where(
        User.role == Role.FAN, Prediction.outcome.is_not(None),
    ).group_by(User.id).subquery()


def standing(row) -> dict:
    values = {field: getattr(row, field) for field in ("rank", "name", "points", "correct", "incorrect", "settled")}
    decided = row.correct + row.incorrect
    return {**values, "accuracy": round(100 * row.correct / decided, 1) if decided else None}


@router.get("/leaderboard")
def leaderboard(session: DbSession, offset: int = Query(0, ge=0, le=100_000)):
    ranked = ranked_fans()
    rows = session.execute(select(ranked).order_by(ranked.c.rank).offset(offset).limit(PAGE_SIZE + 1)).all()
    return {"items": [standing(row) for row in rows[:PAGE_SIZE]], "has_more": len(rows) > PAGE_SIZE}


@router.get("/leaderboard/me")
def own_standing(fan: FanUser, session: DbSession):
    ranked = ranked_fans()
    row = session.execute(select(ranked).where(ranked.c.id == fan.id)).one_or_none()
    if row is None:
        return {"rank": None, "name": fan.name, "points": 0, "correct": 0, "incorrect": 0,
                "settled": 0, "accuracy": None}
    return standing(row)
