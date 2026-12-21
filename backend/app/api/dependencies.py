from typing import Annotated

import jwt
from fastapi import Depends, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import Settings
from app.core.database import DbSession
from app.core.errors import ApiError
from app.core.security import token_subject
from app.models.user import Role, User

bearer = HTTPBearer(auto_error=False)


def get_request_settings(request: Request) -> Settings:
    return request.app.state.settings


RequestSettings = Annotated[Settings, Depends(get_request_settings)]


def unauthorized(message: str = "A valid access token is required.") -> ApiError:
    return ApiError(
        status.HTTP_401_UNAUTHORIZED, "unauthorized", message,
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    session: DbSession,
    settings: RequestSettings,
) -> User:
    if credentials is None:
        raise unauthorized()
    try:
        user_id = token_subject(credentials.credentials, settings)
    except (jwt.InvalidTokenError, ValueError, TypeError, OverflowError):
        raise unauthorized() from None

    user = session.get(User, user_id)
    if user is None:
        raise unauthorized()
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_admin(user: CurrentUser) -> User:
    if user.role != Role.ADMIN:
        raise ApiError(status.HTTP_403_FORBIDDEN, "forbidden", "Administrator access is required.")
    return user

def require_fan(user: CurrentUser) -> User:
    if user.role != Role.FAN:
        raise ApiError(status.HTTP_403_FORBIDDEN, "forbidden", "Fan access is required.")
    return user


FanUser = Annotated[User, Depends(require_fan)]
