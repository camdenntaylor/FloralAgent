"""Live contracts shared by portfolio, agent, concepts, and the API layer."""
from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, HttpUrl, field_validator, model_validator


class Vision(BaseModel):
    venue: str = ""
    palette: list[str] = Field(default_factory=list)
    flowers: list[str] = Field(default_factory=list)
    arrangement: str = ""
    mood: str = ""
    needed_items: dict[str, int] = Field(default_factory=dict)


class PortfolioMatch(BaseModel):
    item_id: UUID
    caption: str
    display_url: str


class GroundedTurn(BaseModel):
    reply: str
    vision: Vision
    sources: list[PortfolioMatch]


ConceptStatus = Literal["pending_review", "approved", "changes_requested"]


class ConceptRequest(BaseModel):
    vision: Vision
    reference_ids: list[UUID] = Field(min_length=1, max_length=3)
    request_id: UUID
    venue_photo_base64: str | None = None


class SubmissionContext(BaseModel):
    pinterest_url: HttpUrl | None = None
    additional_details: str = Field(default="", max_length=3000)

    @field_validator("pinterest_url")
    @classmethod
    def check_pinterest_url(cls, url: HttpUrl | None) -> HttpUrl | None:
        if url is None:
            return None
        host = url.host or ""
        if (
            url.scheme != "https" or url.username is not None or url.password is not None
            or not (host in {"pinterest.com", "pin.it"} or host.endswith(".pinterest.com"))
        ):
            raise ValueError("Enter an HTTPS Pinterest link from pinterest.com or pin.it.")
        return url


class VisionSubmissionRequest(BaseModel):
    request_id: UUID
    reference_ids: list[UUID] = Field(min_length=1, max_length=3)
    context: SubmissionContext = Field(default_factory=SubmissionContext)


class PriceRange(BaseModel):
    low: int = Field(ge=1, le=1_000_000_000)
    high: int = Field(ge=1, le=1_000_000_000)

    @model_validator(mode="after")
    def ordered(self) -> "PriceRange":
        if self.high < self.low:
            raise ValueError("The high estimate must be at least the low estimate.")
        return self


class PriceLine(BaseModel):
    label: str
    quantity: int
    low: int
    high: int


class PricingEstimate(BaseModel):
    range: PriceRange | None = None
    lines: list[PriceLine] = Field(default_factory=list)
    unpriced: list[str] = Field(default_factory=list)
    assumed_quantity: bool = False
    source_url: str


class SubmissionDetails(BaseModel):
    wedding_date: date | None = None
    budget_range: str = ""
    needed_items: dict[str, int] = Field(default_factory=dict)


class SubmittedChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str


class FloristSubmissionDetails(SubmissionDetails):
    context: SubmissionContext = Field(default_factory=SubmissionContext)
    chat_history: list[SubmittedChatMessage] = Field(default_factory=list)


class Concept(BaseModel):
    concept_id: UUID
    display_url: str | None = None
    vision: Vision
    reference_ids: list[UUID]
    status: ConceptStatus
    review_note: str = ""
    placeholder: bool = False  # image model failed and a stand-in was saved
    submitted_board: SubmissionDetails | None = None
    price_range: PriceRange | None = None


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


class ConceptReview(BaseModel):
    concept: Concept
    draft_url: str
    venue_photo_url: str | None = None
    references: list[PortfolioMatch]
    placeholder: bool = False
    submitted_board: FloristSubmissionDetails | None = None
    draft_estimate: PricingEstimate | None = None


class PendingMockupReview(BaseModel):
    session_id: UUID
    client_name: str
    venue: str
    submitted_at: datetime


class ConceptDecision(BaseModel):
    decision: Literal["approved", "changes_requested"]
    note: str = Field(default="", max_length=1000)
    price_range: PriceRange | None = None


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
