"""Human-approval gate for agent-suggested concept images.

The agent can only PROPOSE a concept. Nothing here generates an image until a person
approves the proposal through `approve_proposal`, which is the only code path (besides the
explicit /mockups button) that reaches `create_concept`. Every rule below is plain code,
not a prompt instruction, so the model cannot talk its way around it.
"""
from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from app.config import settings
from app.contracts import Concept, ConceptProposal, ConceptRequest, Vision
from app.db import get_client
from app.services.mockups import (
    ConceptGenerationError,
    ConceptValidationError,
    create_concept,
)
from app.services.sessions import (
    MAX_CONCEPTS_PER_SESSION,
    count_concepts,
    log_guardrail_event,
    proposal_from_row,
    seen_item_ids,
)
from app.tracing import clip, tag_run, traceable

MAX_PENDING = 1
MAX_REFERENCES = 3

# Plain-language reasons. The text goes back to the agent so it can explain the block honestly.
REASONS = {
    "incomplete_vision": "The vision needs at least a color palette and an arrangement focus first.",
    "no_references": "Pick 1 to 3 portfolio photos as references.",
    "too_many_references": "Use at most 3 reference photos.",
    "unseen_reference": "References must be portfolio photos already shown to the client.",
    "concept_cap_reached": (
        f"This session already used its {MAX_CONCEPTS_PER_SESSION} concept images."
    ),
    "pending_exists": "A concept proposal is already waiting for the client's decision.",
}


class ProposalError(Exception):
    status_code = 400


class ProposalBlocked(ProposalError):
    """A guardrail refused the request. `reasons` holds machine-readable codes."""

    status_code = 400

    def __init__(self, reasons: list[str]):
        self.reasons = reasons
        super().__init__("; ".join(REASONS.get(r, r) for r in reasons))


class ProposalNotFound(ProposalError):
    status_code = 404


class ProposalStateError(ProposalError):
    status_code = 409


def check_proposal(
    vision: Vision,
    reference_ids: list[UUID],
    seen_ids: set[UUID],
    concept_count: int,
    pending_count: int,
) -> list[str]:
    """Pure guardrail check. Returns violation codes; an empty list means the proposal may be saved."""
    violations: list[str] = []
    if not vision.palette or not vision.arrangement.strip():
        violations.append("incomplete_vision")
    unique_refs = list(dict.fromkeys(reference_ids))
    if not unique_refs:
        violations.append("no_references")
    elif len(unique_refs) > MAX_REFERENCES:
        violations.append("too_many_references")
    if unique_refs and not set(unique_refs).issubset(seen_ids):
        violations.append("unseen_reference")
    if concept_count >= MAX_CONCEPTS_PER_SESSION:
        violations.append("concept_cap_reached")
    if pending_count >= MAX_PENDING:
        violations.append("pending_exists")
    return violations


def _pending_count(session_id: UUID) -> int:
    result = (
        get_client()
        .table("concept_proposals")
        .select("id", count="exact")
        .eq("session_id", str(session_id))
        .eq("status", "pending")
        .execute()
    )
    return int(result.count or 0)


def _trace_create_inputs(inputs: dict) -> dict:
    vision = inputs.get("vision")
    return {
        "session_id": str(inputs.get("session_id")),
        "reference_ids": [str(x) for x in inputs.get("reference_ids") or []],
        "rationale": clip(inputs.get("rationale")),
        "vision": vision.model_dump() if vision is not None else {},
    }


def _trace_proposal_outputs(proposal: Any) -> dict:
    return {
        "proposal_id": str(getattr(proposal, "proposal_id", "")),
        "status": getattr(proposal, "status", ""),
        "reference_count": len(getattr(proposal, "reference_ids", []) or []),
    }


@traceable(
    run_type="tool",
    name="guardrail_create_proposal",
    process_inputs=_trace_create_inputs,
    process_outputs=_trace_proposal_outputs,
)
def create_proposal(
    session_id: UUID,
    vision: Vision,
    reference_ids: list[UUID],
    rationale: str,
    extra_seen_ids: set[UUID] | None = None,
) -> ConceptProposal:
    """Save a pending proposal if every guardrail passes. Never generates an image."""
    seen = seen_item_ids(session_id) | (extra_seen_ids or set())
    violations = check_proposal(
        vision, reference_ids, seen, count_concepts(session_id), _pending_count(session_id)
    )
    if violations:
        reason = ",".join(violations)
        log_guardrail_event(session_id, "proposal_blocked", reason)
        raise ProposalBlocked(violations)

    unique_refs = list(dict.fromkeys(reference_ids))
    try:
        result = (
            get_client()
            .table("concept_proposals")
            .insert(
                {
                    "session_id": str(session_id),
                    "vision": vision.model_dump(),
                    "reference_ids": [str(x) for x in unique_refs],
                    "rationale": rationale[:500],
                }
            )
            .execute()
        )
    except Exception as exc:
        if "concept_proposals_one_pending_idx" in str(exc) or "duplicate key" in str(exc):
            log_guardrail_event(session_id, "proposal_blocked", "pending_exists")
            raise ProposalBlocked(["pending_exists"]) from exc
        raise
    row = result.data[0]
    log_guardrail_event(session_id, "proposal_created", rationale[:200], UUID(str(row["id"])))
    return proposal_from_row(row)


def _load_row(session_id: UUID, proposal_id: UUID) -> dict:
    result = (
        get_client()
        .table("concept_proposals")
        .select("*")
        .eq("id", str(proposal_id))
        .eq("session_id", str(session_id))
        .limit(1)
        .execute()
    )
    if not result.data:
        raise ProposalNotFound("Proposal not found for this session.")
    return result.data[0]


def _set_status(proposal_id: UUID, status: str, **extra: object) -> None:
    get_client().table("concept_proposals").update({"status": status, **extra}).eq(
        "id", str(proposal_id)
    ).execute()


@traceable(
    run_type="tool",
    name="human_approval_reject_proposal",
    process_outputs=_trace_proposal_outputs,
)
def reject_proposal(session_id: UUID, proposal_id: UUID) -> ConceptProposal:
    row = _load_row(session_id, proposal_id)
    if row["status"] == "rejected":
        return proposal_from_row(row)
    if row["status"] != "pending":
        raise ProposalStateError(f"Proposal is already {row['status']}.")
    now = datetime.now(UTC).isoformat()
    _set_status(proposal_id, "rejected", decided_at=now)
    log_guardrail_event(session_id, "proposal_rejected", "", proposal_id)
    return proposal_from_row({**row, "status": "rejected"})


def _chosen_references(
    session_id: UUID,
    proposal_id: UUID,
    proposed: list[UUID],
    chosen: list[UUID] | None,
) -> list[UUID]:
    """Let the client drop photos from a proposal, never add them. Returns the final list."""
    if chosen is None:
        return proposed
    picked = list(dict.fromkeys(chosen))
    if not picked:
        log_guardrail_event(session_id, "approve_blocked", "no_references", proposal_id)
        raise ProposalBlocked(["no_references"])
    if not set(picked).issubset(set(proposed)):
        log_guardrail_event(session_id, "approve_blocked", "reference_not_in_proposal", proposal_id)
        raise ProposalBlocked(["reference_not_in_proposal"])
    return [ref for ref in proposed if ref in set(picked)]


def _trace_approve_inputs(inputs: dict) -> dict:
    return {
        "session_id": str(inputs.get("session_id")),
        "proposal_id": str(inputs.get("proposal_id")),
        "client_kept_photos": [str(x) for x in inputs.get("reference_ids") or []],
    }


def _trace_concept_outputs(concept: Any) -> dict:
    return {
        "concept_id": str(getattr(concept, "concept_id", "")),
        "status": getattr(concept, "status", ""),
        "placeholder": getattr(concept, "placeholder", False),
    }


@traceable(
    run_type="tool",
    name="human_approval_approve_proposal",
    process_inputs=_trace_approve_inputs,
    process_outputs=_trace_concept_outputs,
)
async def approve_proposal(
    session_id: UUID, proposal_id: UUID, reference_ids: list[UUID] | None = None
) -> Concept:
    """The human gate. Generates exactly one image for an approved proposal, safe to retry.

    `reference_ids` may only narrow a pending proposal's photos; it is ignored afterwards so a
    retry or double click cannot change what was already approved.
    """
    tag_run(session_id=session_id)
    row = _load_row(session_id, proposal_id)
    status = row["status"]
    if status in ("rejected", "failed"):
        log_guardrail_event(session_id, "approve_blocked", f"state_{status}", proposal_id)
        raise ProposalStateError(f"Proposal is already {status}; ask for a new one.")

    refs = [UUID(str(x)) for x in row["reference_ids"]]

    if status == "pending":
        # Re-check at the moment of approval: the cap may have been used up since proposing.
        if count_concepts(session_id) >= MAX_CONCEPTS_PER_SESSION:
            log_guardrail_event(session_id, "approve_blocked", "concept_cap_reached", proposal_id)
            raise ProposalBlocked(["concept_cap_reached"])
        kept = _chosen_references(session_id, proposal_id, refs, reference_ids)
        if kept != refs:
            _set_status(proposal_id, "pending", reference_ids=[str(x) for x in kept])
            log_guardrail_event(
                session_id, "proposal_refs_edited", f"{len(refs)} to {len(kept)}", proposal_id
            )
            refs = kept
        _set_status(
            proposal_id, "approved", decided_at=datetime.now(UTC).isoformat()
        )
        log_guardrail_event(session_id, "proposal_approved", "", proposal_id)

    request = ConceptRequest(
        vision=Vision.model_validate(row["vision"]),
        reference_ids=refs,
        request_id=UUID(str(row["request_id"])),
    )

    # `generated` and `approved` fall through: create_concept is idempotent on request_id,
    # so a double click or a retry after a crash returns the same concept, never a second one.
    try:
        # create_concept is synchronous (it calls the image model), so keep it off the event loop.
        concept = await asyncio.to_thread(create_concept, settings.florist_id, session_id, request)
    except ConceptGenerationError:
        # The image service failed, not the proposal. Leave it `approved` so the client can retry
        # the same approval without proposing again; the request_id keeps it to one concept.
        log_guardrail_event(session_id, "generation_failed", "retryable", proposal_id)
        raise
    except ConceptValidationError as exc:
        _set_status(proposal_id, "failed")
        log_guardrail_event(session_id, "generation_failed", str(exc)[:200], proposal_id)
        raise
    except Exception as exc:
        _set_status(proposal_id, "failed")
        log_guardrail_event(session_id, "generation_failed", type(exc).__name__, proposal_id)
        raise

    if status != "generated":
        _set_status(proposal_id, "generated", concept_id=str(concept.concept_id))
        log_guardrail_event(
            session_id,
            "concept_generated",
            "placeholder" if concept.placeholder else "image",
            proposal_id,
        )
    return concept
