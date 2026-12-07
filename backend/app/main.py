"""Floral Agent API — demo (in-memory) and live (Supabase + Gemini) modes."""
from __future__ import annotations

from uuid import UUID, uuid4

from fastapi import FastAPI, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field, field_validator

from app.agent.live_runner import run_turn
from app.agent.runner import reply
from app.config import settings
from app.contracts import (
    ApproveProposalRequest,
    BriefDisplay,
    BriefRequest,
    Concept,
    ConceptProposal,
    ConceptRequest,
    Vision,
    VisionBrief,
)
from app.models import ChatRequest, Intake, Message, Session
from app.services.briefs import create_brief, get_brief_display, get_brief_pdf
from app.services.image_gen import (
    ImageCapReached,
    ImageGenError,
    as_data_url,
    generate_arrangement_image,
)
from app.services.mockups import ConceptConflictError, ConceptValidationError, create_concept
from app.services.proposals import ProposalError, approve_proposal, reject_proposal
from app.services.sessions import (
    append_message,
    create_live_session,
    load_session,
    update_session_vision,
)

app = FastAPI(title="Floral Agent", version="0.3.0")
sessions: dict[UUID, Session] = {}


class GenerateImageRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=2000)

    @field_validator("prompt")
    @classmethod
    def not_blank(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if not cleaned:
            raise ValueError("Describe the arrangement you want to see.")
        return cleaned


class GenerateImageResponse(BaseModel):
    mime_type: str
    data_url: str


@app.get("/api/health")
def health():
    return {"status": "ok", "mode": settings.app_mode}


@app.post("/api/generate-image", response_model=GenerateImageResponse)
def generate_image(request: GenerateImageRequest):
    try:
        image_bytes, mime_type = generate_arrangement_image(request.prompt)
    except ImageCapReached as exc:
        raise HTTPException(429, str(exc)) from exc
    except ImageGenError as exc:
        raise HTTPException(400, str(exc)) from exc
    return GenerateImageResponse(mime_type=mime_type, data_url=as_data_url(image_bytes, mime_type))


def _demo_session_or_404(session_id: UUID) -> Session:
    if session_id not in sessions:
        raise HTTPException(404, "Session not found")
    return sessions[session_id]


@app.post("/api/sessions", response_model=Session, status_code=201)
async def create_session(intake: Intake):
    if settings.app_mode == "live":
        return create_live_session(intake)
    session = Session(
        id=uuid4(),
        intake=intake,
        vision=Vision(venue=intake.venue_type),
        mode="demo",
    )
    sessions[session.id] = session
    return session


@app.get("/api/sessions/{session_id}", response_model=Session)
async def get_session(session_id: UUID):
    if settings.app_mode == "live":
        try:
            return load_session(session_id)
        except KeyError:
            raise HTTPException(404, "Session not found") from None
    return _demo_session_or_404(session_id)


@app.post("/api/sessions/{session_id}/chat", response_model=Session)
async def chat(session_id: UUID, request: ChatRequest):
    if settings.app_mode == "live":
        try:
            session = load_session(session_id)
        except KeyError:
            raise HTTPException(404, "Session not found") from None
        append_message(session_id, "user", request.message)
        history = session.messages
        turn = await run_turn(
            settings.florist_id,
            history,
            session.vision,
            request.message,
            session.intake,
            session_id=session_id,
        )
        append_message(
            session_id,
            "assistant",
            turn.reply,
            attached_item_ids=[source.item_id for source in turn.sources],
        )
        pinned = list(dict.fromkeys(session.pinned_item_ids + [s.item_id for s in turn.sources]))
        update_session_vision(session_id, turn.vision, pinned_item_ids=pinned)
        return load_session(session_id)

    session = _demo_session_or_404(session_id)
    session.messages.append(Message(role="user", content=request.message))
    session.messages.append(Message(role="assistant", content=reply(session)))
    return session


@app.post("/api/sessions/{session_id}/mockups", response_model=Concept)
async def mockups(session_id: UUID, request: ConceptRequest):
    if settings.app_mode != "live":
        raise HTTPException(400, "Concept generation requires APP_MODE=live")
    try:
        load_session(session_id)
    except KeyError:
        raise HTTPException(404, "Session not found") from None
    try:
        return await create_concept(settings.florist_id, session_id, request)
    except ConceptValidationError as exc:
        raise HTTPException(400, str(exc)) from exc
    except ConceptConflictError as exc:
        raise HTTPException(409, str(exc)) from exc


def _require_live_session(session_id: UUID) -> None:
    if settings.app_mode != "live":
        raise HTTPException(400, "Concept proposals require APP_MODE=live")
    try:
        load_session(session_id)
    except KeyError:
        raise HTTPException(404, "Session not found") from None


@app.post("/api/sessions/{session_id}/proposals/{proposal_id}/approve", response_model=Concept)
async def approve_concept_proposal(
    session_id: UUID, proposal_id: UUID, body: ApproveProposalRequest | None = None
):
    """The human approval gate: the only way an agent proposal turns into a generated image."""
    _require_live_session(session_id)
    try:
        return await approve_proposal(
            session_id, proposal_id, body.reference_ids if body else None
        )
    except ProposalError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc
    except ConceptValidationError as exc:
        raise HTTPException(400, str(exc)) from exc
    except ConceptConflictError as exc:
        raise HTTPException(409, str(exc)) from exc


@app.post("/api/sessions/{session_id}/proposals/{proposal_id}/reject", response_model=ConceptProposal)
async def reject_concept_proposal(session_id: UUID, proposal_id: UUID):
    _require_live_session(session_id)
    try:
        return reject_proposal(session_id, proposal_id)
    except ProposalError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc


@app.post("/api/sessions/{session_id}/brief", response_model=VisionBrief)
async def brief(session_id: UUID, request: BriefRequest):
    if settings.app_mode != "live":
        raise HTTPException(400, "Vision briefs require APP_MODE=live")
    try:
        load_session(session_id)
    except KeyError:
        raise HTTPException(404, "Session not found") from None
    try:
        return create_brief(session_id, request)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.get("/api/briefs/{share_token}", response_model=BriefDisplay)
async def read_brief(share_token: str):
    try:
        return get_brief_display(share_token)
    except KeyError:
        raise HTTPException(404, "Brief not found") from None


@app.get("/api/briefs/{share_token}/pdf")
async def download_brief_pdf(share_token: str):
    try:
        data = get_brief_pdf(share_token)
    except KeyError:
        raise HTTPException(404, "Brief PDF not found") from None
    return Response(
        content=data,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="vision-brief-{share_token}.pdf"'},
    )
