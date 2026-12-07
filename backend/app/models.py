from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.contracts import Concept, ConceptProposal, PortfolioMatch, Vision


class Intake(BaseModel):
    venue_type: str = Field(min_length=1, max_length=200)
    wedding_date: date | None = None
    budget_range: str = Field(default="Not sure yet", max_length=100)
    needed_items: dict[str, int] = Field(default_factory=dict)
    client_name: str = Field(default="", max_length=200)
    client_email: str = Field(default="", max_length=320)


class Message(BaseModel):
    role: Literal["user", "assistant"]
    content: str
    sources: list[PortfolioMatch] = Field(default_factory=list)


class Session(BaseModel):
    id: UUID
    intake: Intake
    messages: list[Message] = Field(default_factory=list)
    vision: Vision = Field(default_factory=Vision)
    concepts: list[Concept] = Field(default_factory=list)
    proposals: list[ConceptProposal] = Field(default_factory=list)
    pinned_item_ids: list[UUID] = Field(default_factory=list)
    mode: Literal["demo", "live"] = "demo"
    brief_share_token: str | None = None


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000, pattern=r"\S")


class VisionBoardUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    venue: str = Field(min_length=1, max_length=200)
    mood: str = Field(max_length=500)
    arrangement: str = Field(max_length=500)
    palette: list[Annotated[str, Field(min_length=1, max_length=100)]] = Field(max_length=30)
    flowers: list[Annotated[str, Field(min_length=1, max_length=100)]] = Field(max_length=30)
    wedding_date: date | None
    budget_range: str = Field(max_length=100)
