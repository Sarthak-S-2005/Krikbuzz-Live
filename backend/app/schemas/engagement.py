from typing import Annotated, Literal
from uuid import UUID, uuid4

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class PredictionInput(Input):
    team_id: UUID


class MessageInput(Input):
    submission_id: UUID = Field(default_factory=uuid4)
    body: Annotated[str, Field(min_length=1, max_length=500, validation_alias=AliasChoices("text", "body"))]

    @field_validator("body")
    @classmethod
    def no_control_characters(cls, body: str) -> str:
        if any(ord(char) < 32 and char not in "\n\t" or 127 <= ord(char) <= 159 for char in body):
            raise ValueError("Enter plain text.")
        return body


class ModerationInput(Input):
    reason: Annotated[str, Field(min_length=1, max_length=300)]

    @field_validator("reason")
    @classmethod
    def no_null_characters(cls, reason: str) -> str:
        if "\0" in reason:
            raise ValueError("Enter a valid moderation reason.")
        return reason


class RestrictionInput(ModerationInput):
    action: Literal["mute", "unmute"]
    minutes: Annotated[int, Field(ge=1, le=1440)] = 15
