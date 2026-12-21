from datetime import datetime

from sqlalchemy import case, func, update
from sqlalchemy.orm import Session

from app.models.cricket import Match
from app.models.engagement import Prediction

POINTS_PER_WIN = 10


def settle_predictions(session: Session, match: Match) -> None:
    """Settle once from a completed match. The caller holds the match write lock."""
    if match.status != "completed":
        return
    outcome = "void" if match.winner_id is None else case(
        (Prediction.team_id == match.winner_id, "correct"), else_="incorrect",
    )
    session.execute(
        update(Prediction).where(Prediction.match_id == match.id, Prediction.outcome.is_(None))
        .values(outcome=outcome, settled_at=func.clock_timestamp())
    )


def prediction_deadline(match: Match, actual_start: datetime | None) -> datetime:
    return min(match.scheduled_at, actual_start) if actual_start else match.scheduled_at


def prediction_status(prediction: Prediction, match: Match, now: datetime) -> str:
    if prediction.outcome:
        return prediction.outcome
    return "pending" if match.status == "scheduled" and now < match.scheduled_at else "locked"


def prediction_view(prediction: Prediction, match: Match, now: datetime, actual_start: datetime | None) -> dict:
    return {
        "match_id": match.id, "match": f"{match.home.name} vs {match.away.name}",
        "team_id": prediction.team_id,
        "team": match.home.name if prediction.team_id == match.home_team_id else match.away.name,
        "winner": (
            match.home.name if match.winner_id == match.home_team_id else match.away.name
        ) if match.winner_id else None,
        "status": prediction_status(prediction, match, now),
        "points": POINTS_PER_WIN if prediction.outcome == "correct" else 0,
        "deadline": prediction_deadline(match, actual_start),
        "created_at": prediction.created_at, "updated_at": prediction.updated_at,
        "settled_at": prediction.settled_at,
    }
