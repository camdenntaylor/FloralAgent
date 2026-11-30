"""Draft live contracts shared by the four implementation tickets. Demo uses models.py."""
from uuid import UUID

from pydantic import BaseModel, Field


class Vision(BaseModel):
    venue: str
    palette: list[str] = Field(default_factory=list)
    flowers: list[str] = Field(default_factory=list)
    arrangement: str = ""
    mood: str = ""


class PortfolioMatch(BaseModel):
    item_id: UUID
    caption: str
    display_url: str  # Short-lived URL for this florist's approved portfolio photo.


class GroundedTurn(BaseModel):
    reply: str
    vision: Vision
    sources: list[PortfolioMatch]  # Only verified items cited in this answer.


class ConceptRequest(BaseModel):
    vision: Vision
    reference_ids: list[UUID] = Field(min_length=1, max_length=3)
    request_id: UUID  # Reuse when retrying this exact confirmed design.


class Concept(BaseModel):
    concept_id: UUID
    display_url: str
    vision: Vision
    reference_ids: list[UUID]
