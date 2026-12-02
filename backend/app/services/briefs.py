"""Compile a Vision Brief (markdown + PDF), store share token, optional email."""
from __future__ import annotations

import secrets
from io import BytesIO
from uuid import UUID

from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

from app.config import settings
from app.contracts import BriefDisplay, BriefRequest, Concept, Vision, VisionBrief
from app.db import (
    BRIEFS_BUCKET,
    CONCEPTS_BUCKET,
    download_bytes,
    get_client,
    signed_url,
    upload_bytes,
)
from app.services.portfolio import matches_for_ids
from app.services.sessions import load_session


def _share_url(token: str) -> str:
    return f"{settings.public_app_url.rstrip('/')}/brief/{token}"


def _pdf_api_path(token: str) -> str:
    return f"/api/briefs/{token}/pdf"


def _markdown(session_id: UUID) -> str:
    session = load_session(session_id)
    lines = [
        f"# Vision Brief — {session.intake.client_name or 'Client'}",
        "",
        f"**Venue:** {session.vision.venue or session.intake.venue_type}",
        f"**Wedding date:** {session.intake.wedding_date or 'TBD'}",
        f"**Budget direction:** {session.intake.budget_range}",
        f"**Mood:** {session.vision.mood or '—'}",
        f"**Arrangement focus:** {session.vision.arrangement or '—'}",
        f"**Palette:** {', '.join(session.vision.palette) or '—'}",
        f"**Flowers:** {', '.join(session.vision.flowers) or '—'}",
        "",
        "## Conversation highlights",
    ]
    for message in session.messages[-8:]:
        prefix = "Client" if message.role == "user" else "Studio guide"
        lines.append(f"- **{prefix}:** {message.content[:400]}")
    if session.concepts:
        lines.extend(["", "## AI concepts (inspiration only — require florist review)"])
        for concept in session.concepts:
            lines.append(
                f"- Concept `{concept.concept_id}` with {len(concept.reference_ids)} references"
            )
    lines.extend(
        [
            "",
            "_This brief is a communication aid, not a quote, availability promise, or exact product recipe._",
        ]
    )
    return "\n".join(lines)


def _pdf_bytes(markdown: str) -> bytes:
    buffer = BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=letter)
    _width, height = letter
    y = height - 54
    pdf.setFont("Helvetica-Bold", 14)
    pdf.drawString(54, y, "Floral Vision Brief")
    y -= 28
    pdf.setFont("Helvetica", 10)
    for line in markdown.splitlines():
        if y < 54:
            pdf.showPage()
            pdf.setFont("Helvetica", 10)
            y = height - 54
        pdf.drawString(54, y, line[:110])
        y -= 14
    pdf.save()
    return buffer.getvalue()


def _send_email(to_email: str, share_url: str, pdf_url: str, markdown: str) -> str | None:
    if not to_email:
        return None
    body = (
        f"Your floral vision brief is ready.\n\n"
        f"View: {share_url}\n"
        f"PDF: {pdf_url}\n\n"
        f"{markdown}"
    )
    if not settings.resend_api_key:
        print(f"[brief-email-stub] to={to_email}\n{body[:700]}")
        return to_email
    try:
        import httpx

        response = httpx.post(
            "https://api.resend.com/emails",
            headers={"Authorization": f"Bearer {settings.resend_api_key}"},
            json={
                "from": "Vision Studio <onboarding@resend.dev>",
                "to": [to_email],
                "subject": "Wedding floral vision brief",
                "text": body,
            },
            timeout=30.0,
        )
        response.raise_for_status()
        return to_email
    except Exception as exc:  # noqa: BLE001 — network/provider failures should not block brief creation
        print(f"[brief-email-error] {exc}")
        return None


def create_brief(session_id: UUID, request: BriefRequest) -> VisionBrief:
    if not request.approved:
        raise ValueError("Client approval is required before submitting a vision brief.")
    session = load_session(session_id)
    markdown = _markdown(session_id)
    pdf_bytes = _pdf_bytes(markdown)
    share_token = secrets.token_urlsafe(16)
    object_path = f"{share_token}.pdf"
    upload_bytes(BRIEFS_BUCKET, object_path, pdf_bytes, "application/pdf")
    get_client().table("vision_briefs").insert(
        {
            "session_id": str(session_id),
            "share_token": share_token,
            "summary_markdown": markdown,
            "selected_item_ids": [str(i) for i in session.pinned_item_ids],
            "pdf_url": object_path,
        }
    ).execute()
    get_client().table("vision_sessions").update({"status": "submitted"}).eq(
        "id", str(session_id)
    ).execute()
    share_url = _share_url(share_token)
    pdf_path = _pdf_api_path(share_token)
    absolute_pdf = f"{settings.public_app_url.rstrip('/')}{pdf_path}"
    email = request.client_email or session.intake.client_email
    emailed = _send_email(email, share_url, absolute_pdf, markdown)
    return VisionBrief(
        share_token=share_token,
        summary_markdown=markdown,
        share_path=f"/brief/{share_token}",
        share_url=share_url,
        pdf_path=pdf_path,
        emailed_to=emailed,
    )


def get_brief_row(share_token: str) -> dict:
    result = (
        get_client()
        .table("vision_briefs")
        .select("*")
        .eq("share_token", share_token)
        .limit(1)
        .execute()
    )
    if not result.data:
        raise KeyError(share_token)
    return result.data[0]


def get_brief_pdf(share_token: str) -> bytes:
    row = get_brief_row(share_token)
    object_path = row.get("pdf_url") or ""
    if not object_path or object_path.startswith("memory://"):
        raise KeyError(share_token)
    return download_bytes(BRIEFS_BUCKET, object_path)


def get_brief_display(share_token: str) -> BriefDisplay:
    row = get_brief_row(share_token)
    session_id = UUID(str(row["session_id"]))
    session = load_session(session_id)
    selected_ids = [UUID(str(x)) for x in (row.get("selected_item_ids") or [])]
    if not selected_ids:
        selected_ids = list(session.pinned_item_ids)
    references = matches_for_ids(selected_ids, settings.florist_id)
    concepts: list[Concept] = []
    concept_rows = (
        get_client()
        .table("concepts")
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
                vision=Vision.model_validate(concept.get("vision") or {}),
                reference_ids=[UUID(str(x)) for x in (concept.get("reference_ids") or [])],
            )
        )
    wedding = session.intake.wedding_date.isoformat() if session.intake.wedding_date else None
    return BriefDisplay(
        share_token=share_token,
        client_name=session.intake.client_name or "",
        wedding_date=wedding,
        budget_range=session.intake.budget_range,
        vision=session.vision,
        summary_markdown=row.get("summary_markdown") or "",
        references=references,
        concepts=concepts,
        pdf_path=_pdf_api_path(share_token),
        share_url=_share_url(share_token),
    )
