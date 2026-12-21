from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel
from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert

from app.api.dependencies import CurrentUser
from app.core.database import DbSession
from app.models.cricket import Match
from app.models.engagement import MatchFavorite
from app.schemas.cricket import MatchView
from app.services.matches import get_match, match_listing, match_view


def private_response(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(prefix="/api/account/favorites", tags=["favorites"], dependencies=[Depends(private_response)])


class FavoriteStatus(BaseModel):
    saved: bool


@router.get("")
def list_favorites(
    session: DbSession, user: CurrentUser,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    offset: Annotated[int, Query(ge=0, le=10000)] = 0,
) -> list[MatchView]:
    statement = (match_listing().join(MatchFavorite, MatchFavorite.match_id == Match.id)
                 .where(MatchFavorite.user_id == user.id).order_by(MatchFavorite.saved_at.desc(), Match.id)
                 .offset(offset).limit(limit))
    return [match_view(match) for match in session.scalars(statement)]


@router.get("/{match_id}")
def favorite_status(match_id: UUID, session: DbSession, user: CurrentUser) -> FavoriteStatus:
    get_match(session, match_id)
    return FavoriteStatus(saved=session.get(MatchFavorite, (user.id, match_id)) is not None)


@router.put("/{match_id}")
def save_favorite(match_id: UUID, session: DbSession, user: CurrentUser) -> FavoriteStatus:
    get_match(session, match_id)
    session.execute(insert(MatchFavorite).values(user_id=user.id, match_id=match_id).on_conflict_do_nothing())
    session.commit()
    return FavoriteStatus(saved=True)


@router.delete("/{match_id}")
def remove_favorite(match_id: UUID, session: DbSession, user: CurrentUser) -> FavoriteStatus:
    session.execute(delete(MatchFavorite).where(MatchFavorite.user_id == user.id, MatchFavorite.match_id == match_id))
    session.commit()
    return FavoriteStatus(saved=False)
