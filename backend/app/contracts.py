"""Live contracts shared by portfolio, agent, concepts, and the API layer."""
from uuid import UUID

from pydantic import BaseModel, Field


class Vision(BaseModel):
    venue: str = ""
    palette: list[str] = Field(default_factory=list)
    flowers: list[str] = Field(default_factory=list)
    arrangement: str = ""
    mood: str = ""


class PortfolioMatch(BaseModel):
    item_id: UUID
    caption: str
    display_url: str


class GroundedTurn(BaseModel):
    reply: str
    vision: Vision
    sources: list[PortfolioMatch]


class ConceptRequest(BaseModel):
    vision: Vision
    reference_ids: list[UUID] = Field(min_length=1, max_length=3)
    request_id: UUID


class Concept(BaseModel):
    concept_id: UUID
    display_url: str
    vision: Vision
    reference_ids: list[UUID]
    label: str = "AI concept — inspiration requiring florist review"
    placeholder: bool = False  # True when the image model failed and a stand-in was saved


class ConceptProposal(BaseModel):
    """An agent-suggested concept image that waits for a human decision. Never an image itself."""

    proposal_id: UUID
    status: str  # pending, approved, rejected, generated, failed
    vision: Vision
    reference_ids: list[UUID]
    references: list[PortfolioMatch] = Field(default_factory=list)
    rationale: str = ""
    concept_id: UUID | None = None


class ApproveProposalRequest(BaseModel):
    """Optional body for approve: drop photos from the proposal (never add new ones)."""

    reference_ids: list[UUID] | None = None


class BriefRequest(BaseModel):
    client_name: str = ""
    client_email: str = ""
    approved: bool = True


class VisionBrief(BaseModel):
    share_token: str
    summary_markdown: str
    share_path: str
    share_url: str
    pdf_path: str
    emailed_to: str | None = None


class BriefDisplay(BaseModel):
    share_token: str
    client_name: str = ""
    wedding_date: str | None = None
    budget_range: str = ""
    vision: Vision = Field(default_factory=Vision)
    summary_markdown: str
    references: list[PortfolioMatch] = Field(default_factory=list)
    concepts: list[Concept] = Field(default_factory=list)
    pdf_path: str
    share_url: str
    disclaimer: str = (
        "This brief is a communication aid, not a quote, availability promise, or exact product recipe."
    )
