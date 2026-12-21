from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, SecretStr, StringConstraints, field_validator

from app.models.user import Role

PASSWORD_MIN_LENGTH = 12
PASSWORD_MAX_LENGTH = 128


class EmailInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr

    @field_validator("email")
    @classmethod
    def normalize_email(cls, email: str) -> str:
        return email.lower()


class SignupInput(EmailInput):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    password: Annotated[SecretStr, Field(min_length=PASSWORD_MIN_LENGTH, max_length=PASSWORD_MAX_LENGTH)]

    @field_validator("name")
    @classmethod
    def reject_null_character(cls, name: str) -> str:
        if "\x00" in name:
            raise ValueError("Name contains an invalid character.")
        return name


class LoginInput(EmailInput):
    password: Annotated[SecretStr, Field(min_length=1, max_length=PASSWORD_MAX_LENGTH)]


class UserPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    email: str
    role: Role
    created_at: datetime


class AuthResponse(BaseModel):
    token: str
    user: UserPublic
