"""Explicitly seed one synthetic match and its reusable lineups."""
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import DatabaseSettings
from app.core.database import database_engine
from app.models.cricket import Match
from app.schemas.cricket import MatchInput, TeamInput
from app.services.matches import create_match, create_team
from app.services.scoring import CricketError

DEMO_ID = UUID("cc25f02b-b43e-4b5f-95f2-6ff9c7536b91")
DEMO_TEAMS = (
    TeamInput(name="Harbour Hawks", code="HH", players=[
        "Aarav Shah", "Dev Patel", "Kiran Rao", "Rohan Sen", "Arjun Das", "Kabir Bose",
    ]),
    TeamInput(name="Summit Strikers", code="SS", players=[
        "Ishan Mehta", "Neil Sharma", "Veer Joshi", "Samir Gill", "Dhruv Ray", "Nikhil Sethi",
    ]),
)


def seed(session: Session) -> UUID:
    session.execute(text("SELECT pg_advisory_xact_lock(67281042)"))
    if session.get(Match, DEMO_ID) is None:
        team_ids = [create_team(session, data).id for data in DEMO_TEAMS]
        create_match(session, MatchInput(
            home_team_id=team_ids[0], away_team_id=team_ids[1], venue="Harbour Cricket Ground",
            format="Custom", overs_limit=2, scheduled_at=datetime.now(UTC), simulated=True,
        ), match_id=DEMO_ID)
    return DEMO_ID


def main():
    engine = database_engine(DatabaseSettings().database_url)
    try:
        with Session(engine) as session, session.begin():
            match_id = seed(session)
    except CricketError as exc:
        raise SystemExit(str(exc)) from None
    finally:
        engine.dispose()
    print(f"Demo match ready: /matches/{match_id}")


if __name__ == "__main__":
    main()
