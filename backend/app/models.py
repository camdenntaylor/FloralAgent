from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class Intake(BaseModel):
    venue_type: str = Field(min_length=1, max_length=200)
    wedding_date: date | None = None
    budget_range: str = Field(default="Not sure yet", max_length=100)
    needed_items: dict[str, int] = Field(default_factory=dict)


class Message(BaseModel):
    role: Literal["user", "assistant"]
    content: str


class Session(BaseModel):
    id: UUID
    intake: Intake
    messages: list[Message] = Field(default_factory=list)
    mode: Literal["demo"] = "demo"


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000, pattern=r"\S")
