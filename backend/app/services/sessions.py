"""Persist and hydrate vision sessions for live mode."""
from __future__ import annotations

from datetime import date
from typing import Any
from uuid import UUID, uuid4

from app.config import settings
from app.contracts import Concept, ConceptProposal, Vision
from app.db import CONCEPTS_BUCKET, get_client, signed_url
from app.models import Intake, Message, Session
from app.services.portfolio import matches_for_ids

# Cost guardrail: generated concept images allowed per session (agent proposals and the button).
MAX_CONCEPTS_PER_SESSION = 3


def count_concepts(session_id: UUID) -> int:
    result = (
        get_client()
        .table("concepts")
        .select("id", count="exact")
        .eq("session_id", str(session_id))
        .execute()
    )
    return int(result.count or 0)


def log_guardrail_event(
    session_id: UUID, event: str, reason: str = "", proposal_id: UUID | None = None
) -> None:
    """Append to the guardrail audit trail. Logging must never break the request."""
    try:
        get_client().table("guardrail_events").insert(
            {
                "session_id": str(session_id),
                "proposal_id": str(proposal_id) if proposal_id else None,
                "event": event,
                "reason": reason,
            }
        ).execute()
    except Exception as exc:  # noqa: BLE001 - audit logging is best effort
        print(f"[guardrail-event-error] {event}: {exc}")


def proposal_from_row(row: dict[str, Any]) -> ConceptProposal:
    ref_ids = [UUID(str(x)) for x in (row.get("reference_ids") or [])]
    concept_id = row.get("concept_id")
    return ConceptProposal(
        proposal_id=UUID(str(row["id"])),
        status=row.get("status") or "pending",
        vision=_parse_vision(row.get("vision")),
        reference_ids=ref_ids,
        references=matches_for_ids(ref_ids, settings.florist_id),
        rationale=row.get("rationale") or "",
        concept_id=UUID(str(concept_id)) if concept_id else None,
    )


def _vision_from_intake(intake: Intake) -> Vision:
    return Vision(venue=intake.venue_type, palette=[], flowers=[], arrangement="", mood="")


def _parse_vision(raw: Any) -> Vision:
    if isinstance(raw, Vision):
        return raw
    if isinstance(raw, dict):
        return Vision.model_validate(raw)
    return Vision()


def create_live_session(intake: Intake) -> Session:
    client = get_client()
    session_id = uuid4()
    vision = _vision_from_intake(intake)
    row = {
        "id": str(session_id),
        "florist_id": str(settings.florist_id),
        "client_name": intake.client_name or None,
        "client_email": intake.client_email or None,
        "wedding_date": intake.wedding_date.isoformat() if intake.wedding_date else None,
        "venue_type": intake.venue_type,
        "budget_range": intake.budget_range,
        "needed_items": intake.needed_items,
        "palette": vision.palette,
        "style_notes": vision.mood,
        "vision": vision.model_dump(),
        "pinned_item_ids": [],
        "status": "active",
    }
    client.table("vision_sessions").insert(row).execute()
    return Session(
        id=session_id,
        intake=intake,
        vision=vision,
        mode="live",
    )


def load_session(session_id: UUID) -> Session:
    client = get_client()
    result = (
        client.table("vision_sessions")
        .select("*")
        .eq("id", str(session_id))
        .limit(1)
        .execute()
    )
    if not result.data:
        raise KeyError(session_id)
    row = result.data[0]
    wedding = row.get("wedding_date")
    intake = Intake(
        venue_type=row.get("venue_type") or "",
        wedding_date=date.fromisoformat(wedding) if wedding else None,
        budget_range=row.get("budget_range") or "Not sure yet",
        needed_items=row.get("needed_items") or {},
        client_name=row.get("client_name") or "",
        client_email=row.get("client_email") or "",
    )
    vision = _parse_vision(row.get("vision"))
    if not vision.venue:
        vision.venue = intake.venue_type
    pinned = [UUID(str(x)) for x in (row.get("pinned_item_ids") or [])]

    msg_result = (
        client.table("session_messages")
        .select("*")
        .eq("session_id", str(session_id))
        .order("created_at")
        .execute()
    )
    messages: list[Message] = []
    for msg in msg_result.data or []:
        role = msg.get("role")
        if role not in ("user", "assistant"):
            continue
        attached = [UUID(str(x)) for x in (msg.get("attached_item_ids") or [])]
        sources = matches_for_ids(attached, settings.florist_id) if role == "assistant" else []
        messages.append(Message(role=role, content=msg.get("content") or "", sources=sources))

    concepts: list[Concept] = []
    concept_rows = (
        client.table("concepts")
        .select("*")
        .eq("session_id", str(session_id))
        .order("created_at")
        .execute()
    )
    for concept in concept_rows.data or []:
        concepts.append(
            Concept(
                concept_id=UUID(str(concept["id"])),
                display_url=signed_url(CONCEPTS_BUCKET, concept["object_path"]),
                vision=_parse_vision(concept.get("vision")),
                reference_ids=[UUID(str(x)) for x in (concept.get("reference_ids") or [])],
                placeholder=str(concept.get("model") or "").endswith("+placeholder"),
            )
        )

    proposal_rows = (
        client.table("concept_proposals")
        .select("*")
        .eq("session_id", str(session_id))
        .order("created_at")
        .execute()
    )
    proposals = [proposal_from_row(row) for row in proposal_rows.data or []]

    brief_token = None
    briefs = (
        client.table("vision_briefs")
        .select("share_token")
        .eq("session_id", str(session_id))
        .order("created_at", desc=True)
        .limit(1)
        .execute()
    )
    if briefs.data:
        brief_token = briefs.data[0].get("share_token")

    return Session(
        id=session_id,
        intake=intake,
        messages=messages,
        vision=vision,
        concepts=concepts,
        proposals=proposals,
        pinned_item_ids=pinned,
        mode="live",
        brief_share_token=brief_token,
    )


def append_message(
    session_id: UUID,
    role: str,
    content: str,
    attached_item_ids: list[UUID] | None = None,
) -> None:
    get_client().table("session_messages").insert(
        {
            "session_id": str(session_id),
            "role": role,
            "content": content,
            "attached_item_ids": [str(i) for i in (attached_item_ids or [])],
        }
    ).execute()


def update_session_vision(session_id: UUID, vision: Vision, pinned_item_ids: list[UUID] | None = None) -> None:
    payload: dict[str, Any] = {
        "vision": vision.model_dump(),
        "palette": vision.palette,
        "style_notes": vision.mood or vision.arrangement,
        "venue_type": vision.venue or None,
    }
    if pinned_item_ids is not None:
        payload["pinned_item_ids"] = [str(i) for i in pinned_item_ids]
    get_client().table("vision_sessions").update(payload).eq("id", str(session_id)).execute()


def seen_item_ids(session_id: UUID) -> set[UUID]:
    session = load_session(session_id)
    ids = set(session.pinned_item_ids)
    for message in session.messages:
        for source in message.sources:
            ids.add(source.item_id)
    return ids
