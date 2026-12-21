from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.services.ai.providers import Source


class Question(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    question: Annotated[str, Field(min_length=3, max_length=320)]


class Answer(BaseModel):
    answer: Annotated[str, Field(min_length=1, max_length=1200)]
    source: Source
    sequence: int
    simulated: bool
    topic: Literal["situation", "chase", "over", "leader", "turning", "innings", "rate", "toss", "unavailable"]


class Commentary(BaseModel):
    sequence: int
    text: Annotated[str, Field(max_length=600)] | None
    source: Source


class Summary(BaseModel):
    key: Literal["innings-1", "innings-2", "match"]
    text: Annotated[str, Field(max_length=1200)]
    source: Source


class Insights(BaseModel):
    commentary: Annotated[list[Commentary], Field(max_length=40)]
    summaries: Annotated[list[Summary], Field(max_length=3)]
    mode: Literal["local", "configured", "unconfigured", "available", "degraded"]
