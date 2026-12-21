from fastapi import APIRouter, Response, status

from app.api.dependencies import CurrentUser, RequestSettings, unauthorized
from app.core.database import DbSession
from app.core.errors import ApiError
from app.core.security import issue_access_token
from app.models.user import Role
from app.schemas.auth import AuthResponse, LoginInput, SignupInput, UserPublic
from app.services.accounts import DuplicateEmailError, authenticate, create_account

router = APIRouter(prefix="/api/auth", tags=["authentication"])


@router.post("/signup", status_code=status.HTTP_201_CREATED)
def signup(data: SignupInput, session: DbSession, settings: RequestSettings, response: Response) -> AuthResponse:
    try:
        user = create_account(session, data, Role.FAN)
    except DuplicateEmailError:
        raise ApiError(status.HTTP_409_CONFLICT, "email_in_use", "An account already uses this email.") from None
    response.headers["Cache-Control"] = "no-store"
    return AuthResponse(token=issue_access_token(user.id, settings), user=UserPublic.model_validate(user))


@router.post("/login")
def login(data: LoginInput, session: DbSession, settings: RequestSettings, response: Response) -> AuthResponse:
    user = authenticate(session, data)
    if user is None:
        raise unauthorized("Invalid email or password.")
    response.headers["Cache-Control"] = "no-store"
    return AuthResponse(token=issue_access_token(user.id, settings), user=UserPublic.model_validate(user))


@router.get("/me")
def me(user: CurrentUser, response: Response) -> UserPublic:
    response.headers["Cache-Control"] = "no-store"
    return UserPublic.model_validate(user)
