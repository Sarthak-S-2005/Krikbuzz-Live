from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.security import DUMMY_HASH, password_hasher, verify_password
from app.models.user import Role, User
from app.schemas.auth import LoginInput, SignupInput


class DuplicateEmailError(Exception):
    pass


def create_account(session: Session, data: SignupInput, role: Role) -> User:
    statement = (
        insert(User)
        .values(
            name=data.name,
            email=data.email,
            password_hash=password_hasher.hash(data.password.get_secret_value()),
            role=role,
        )
        .on_conflict_do_nothing(constraint="uq_users_email")
        .returning(User)
    )
    user = session.scalar(statement)
    if user is None:
        session.rollback()
        raise DuplicateEmailError
    session.commit()
    return user


def authenticate(session: Session, data: LoginInput) -> User | None:
    user = session.scalar(select(User).where(User.email == data.email))
    encoded = user.password_hash if user is not None else DUMMY_HASH
    password = data.password.get_secret_value()
    if not verify_password(password, encoded) or user is None:
        return None

    if password_hasher.check_needs_rehash(encoded):
        user.password_hash = password_hasher.hash(password)
        session.commit()
    return user
