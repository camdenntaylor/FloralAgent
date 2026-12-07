"""Florist decisions and the single client-visible mockup for a session."""
from __future__ import annotations

import logging
from datetime import UTC, datetime
from uuid import UUID

from app.contracts import Concept, ConceptDecision, ConceptReview, PendingMockupReview, Vision
from app.db import CONCEPTS_BUCKET, download_bytes, get_client, rpc, signed_url
from app.services.portfolio import matches_for_ids
from app.tracing import clip, traceable

logger = logging.getLogger("uvicorn.error")


class ReviewConflictError(Exception):
    pass


def pending_reviews_for_florist(florist_id: UUID) -> list[PendingMockupReview]:
    rows = rpc("pending_mockup_reviews", {"p_florist_id": str(florist_id)})
    return [PendingMockupReview.model_validate(row) for row in rows]


def latest_concept(session_id: UUID) -> dict | None:
    result = (
        get_client().table("concepts")
        .select("*")
        .eq("session_id", str(session_id))
        .order("created_at", desc=True)
        .order("id", desc=True)
        .limit(1)
        .execute()
    )
    return result.data[0] if result.data else None


def concept_display(session_id: UUID, row: dict, *, share_token: str | None = None) -> Concept:
    concept_id = UUID(row["id"])
    status = row["review_status"]
    display_url = None
    if status == "approved":
        root = f"/api/sessions/{session_id}" if share_token is None else f"/api/briefs/{share_token}"
        display_url = f"{root}/mockups/{concept_id}/image"
    return Concept(
        concept_id=concept_id,
        display_url=display_url,
        vision=Vision.model_validate(row["vision"]),
        reference_ids=row["reference_ids"],
        status=status,
        review_note=row.get("review_note") or "",
        placeholder=str(row.get("model") or "").endswith("+placeholder"),
        submitted_board=row.get("submission_details") if status == "approved" else None,
        price_range=row.get("approved_price_range") if status == "approved" else None,
    )


def released_image(session_id: UUID, concept_id: UUID) -> bytes:
    row = latest_concept(session_id)
    if row is None or row["id"] != str(concept_id):
        raise KeyError(concept_id)
    if row["review_status"] != "approved":
        logger.info("mockup.release_blocked session=%s concept=%s", session_id, concept_id)
        raise ReviewConflictError("The florist has not approved this mockup.")
    data = download_bytes(CONCEPTS_BUCKET, row["object_path"])
    logger.info("mockup.released session=%s concept=%s", session_id, concept_id)
    return data


def review_for_florist(session_id: UUID, florist_id: UUID) -> ConceptReview:
    row = _reviewable_concept(session_id, florist_id)
    concept = concept_display(session_id, row)
    venue_path = row.get("venue_photo_path")
    return ConceptReview(
        concept=concept,
        draft_url=signed_url(CONCEPTS_BUCKET, row["object_path"], expires_in=300),
        venue_photo_url=signed_url(CONCEPTS_BUCKET, venue_path, expires_in=300) if venue_path else None,
        references=matches_for_ids(concept.reference_ids, florist_id),
        placeholder=row["model"].endswith("+placeholder"),
        submitted_board=row.get("submission_details"),
        draft_estimate=row.get("draft_estimate"),
    )


def _reviewable_concept(session_id: UUID, florist_id: UUID) -> dict:
    result = (
        get_client().table("vision_sessions")
        .select("id")
        .eq("id", str(session_id))
        .eq("florist_id", str(florist_id))
        .limit(1)
        .execute()
    )
    if result.data:
        row = latest_concept(session_id)
        if row is not None:
            return row
    raise KeyError(session_id)


def _trace_decision_inputs(inputs: dict) -> dict:
    decision = inputs.get("decision")
    return {
        "session_id": str(inputs.get("session_id")),
        "concept_id": str(inputs.get("concept_id")),
        "decision": getattr(decision, "decision", ""),
        "note": clip(getattr(decision, "note", "")),
    }


@traceable(
    run_type="tool",
    name="florist_review_decision",
    process_inputs=_trace_decision_inputs,
    process_outputs=lambda concept: {
        "concept_id": str(getattr(concept, "concept_id", "")),
        "status": getattr(concept, "status", ""),
    },
)
def decide_review(
    session_id: UUID, florist_id: UUID, concept_id: UUID, decision: ConceptDecision,
) -> Concept:
    row = _reviewable_concept(session_id, florist_id)
    if row["id"] != str(concept_id):
        raise ReviewConflictError("A newer mockup is ready. Reload it before reviewing.")
    note = decision.note.strip()
    updates = {
        "review_status": decision.decision,
        "review_note": note,
        "reviewed_at": datetime.now(UTC).isoformat(),
    }
    if decision.decision == "approved" and row["model"].endswith("+placeholder"):
        raise ReviewConflictError("Generate a new mockup before approving.")
    requested_range = decision.price_range.model_dump() if decision.price_range else None
    if (
        row["review_status"] == decision.decision and row["review_note"] == note
        and (requested_range is None or requested_range == row.get("approved_price_range"))
    ):
        return concept_display(session_id, row)
    if decision.decision == "approved" and row.get("submission_details") is not None:
        draft = row.get("draft_estimate") or {}
        price_range = requested_range or (draft.get("range") if not draft.get("unpriced") else None)
        if price_range is None:
            raise ReviewConflictError("Enter a ballpark price range before approving this vision board.")
        updates["approved_price_range"] = price_range
    result = (
        get_client().table("concepts")
        .update(updates)
        .eq("id", str(concept_id))
        .eq("session_id", str(session_id))
        .eq("review_status", "pending_review")
        .execute()
    )
    if not result.data:
        raise ReviewConflictError("This mockup already has a decision. Reload the review.")
    logger.info("mockup.%s session=%s concept=%s", decision.decision, session_id, concept_id)
    return concept_display(session_id, result.data[0])
