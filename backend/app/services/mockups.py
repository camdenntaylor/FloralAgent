"""C. Generate from the confirmed client vision and the florist's actual images."""
from __future__ import annotations

import base64
import binascii
import hashlib
import io
import json
import re
from typing import Any
from uuid import UUID, uuid4

import httpx
from google.genai import types
from google.genai.errors import APIError
from openai import OpenAIError
from PIL import Image, ImageDraw, ImageFont, ImageOps
from postgrest.exceptions import APIError as PostgrestError

from app.config import settings
from app.contracts import Concept, ConceptRequest, FloristSubmissionDetails, Vision
from app.db import (
    CONCEPTS_BUCKET,
    PORTFOLIO_BUCKET,
    download_bytes,
    get_client,
    upload_bytes,
)
from app.gemini_client import get_genai
from app.openai_client import get_openai, openai_enabled
from app.services.concept_reviews import concept_display, logger
from app.services.portfolio import get_portfolio_rows
from app.services.pricing_tool import estimate_pricing
from app.services.sessions import (
    MAX_CONCEPTS_PER_SESSION,
    count_concepts,
    log_guardrail_event,
    seen_item_ids,
)
from app.tracing import traceable


class ConceptConflictError(Exception):
    pass


class ConceptValidationError(Exception):
    pass


class ConceptGenerationError(Exception):
    pass


def _venue_photo(encoded: str) -> bytes:
    if len(encoded) > 11_184_812:
        raise ConceptValidationError("Choose a venue photo under 8 MB.")
    try:
        data = base64.b64decode(encoded, validate=True)
        if len(data) > 8 * 1024 * 1024:
            raise ConceptValidationError("Choose a venue photo under 8 MB.")
        with Image.open(io.BytesIO(data), formats=["JPEG", "PNG", "WEBP"]) as photo:
            if photo.width * photo.height > 25_000_000:
                raise ConceptValidationError("Choose a venue photo under 25 megapixels.")
            photo = ImageOps.exif_transpose(photo).convert("RGB")
            photo.thumbnail((1600, 1600))
            output = io.BytesIO()
            photo.save(output, format="JPEG", quality=90)
            return output.getvalue()
    except (binascii.Error, OSError, Image.DecompressionBombError, ValueError) as exc:
        raise ConceptValidationError(
            "That file isn't a supported image. Use a JPEG, PNG, or WebP photo. "
            "AVIF and HEIC files, even if renamed .png, aren't supported."
        ) from exc


def _placeholder_png(vision: ConceptRequest) -> bytes:
    image = Image.new("RGB", (1024, 1024), color=(246, 244, 238))
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default()
    lines = [
        "AI CONCEPT PLACEHOLDER",
        "Inspiration requiring florist review",
        f"Venue: {vision.vision.venue}",
        f"Mood: {vision.vision.mood}",
        f"Palette: {', '.join(vision.vision.palette)}",
        f"Flowers: {', '.join(vision.vision.flowers)}",
        "(Image model unavailable or quota exceeded)",
    ]
    y = 80
    for line in lines:
        draw.text((64, y), line[:80], fill=(48, 79, 62), font=font)
        y += 48
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _generate_with_openai(prompt: str, images: list[tuple[bytes, str]]) -> bytes | None:
    client = get_openai()
    if images:
        extensions = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp"}
        result = client.images.edit(
            model=settings.openai_image_model,
            image=[(f"input-{i}.{extensions[mime]}", data, mime)
                   for i, (data, mime) in enumerate(images)],
            prompt=prompt,
            size="auto",
        )
    else:
        result = client.images.generate(model=settings.openai_image_model, prompt=prompt)
    b64 = result.data[0].b64_json if result.data else None
    return base64.b64decode(b64) if b64 else None


def _generate_with_gemini(prompt: str, images: list[tuple[bytes, str]]) -> bytes | None:
    client = get_genai()
    parts: list[types.Part] = [types.Part.from_text(text=prompt)]
    for data, mime in images:
        parts.append(types.Part.from_bytes(data=data, mime_type=mime))
    response = client.models.generate_content(
        model=settings.image_model,
        contents=[types.Content(role="user", parts=parts)],
        config=types.GenerateContentConfig(response_modalities=["IMAGE"]),
    )
    for candidate in response.candidates or []:
        for part in candidate.content.parts if candidate.content else []:
            inline = getattr(part, "inline_data", None)
            if not part.thought and inline and inline.data:
                return bytes(inline.data)
    return None


def _gemini_failure(exc: APIError) -> str:
    if exc.code == 429:
        message = exc.message or ""
        if "free_tier" in message.lower() and re.search(r"\blimit:\s*0\b", message):
            return (
                "This Gemini project has no free-tier image generation quota. "
                "The studio needs a Gemini API project with image generation enabled."
            )
        return "Gemini image generation is over its quota. Try again later."
    if exc.code in (401, 403):
        return "The studio's Gemini API key lacks access to image generation."
    if exc.code == 404:
        return "The configured Gemini image model is unavailable. Check IMAGE_MODEL in the backend."
    if exc.code == 400:
        return "Gemini rejected the image request. Check the image model and selected photos."
    return "Gemini image generation is temporarily unavailable. Try again later."


def _generate_with_refs(prompt: str, images: list[tuple[bytes, str]]) -> tuple[bytes, str]:
    failure = "The studio has no image provider configured."
    if openai_enabled():
        try:
            image = _generate_with_openai(prompt, images)
            if image:
                return image, settings.openai_image_model
            failure = "OpenAI returned no image. Try another venue photo or reference."
        except (OpenAIError, OSError, ValueError) as exc:
            status = getattr(exc, "status_code", None)
            logger.warning("mockup.provider_failed provider=openai status=%s", status)
            failure = "OpenAI image generation failed. Check the studio's image model and API access."
    if settings.gemini_api_key:
        try:
            image = _generate_with_gemini(prompt, images)
            if image:
                return image, settings.image_model
            failure = "Gemini returned no image. Try another venue photo or reference."
        except APIError as exc:
            logger.warning(
                "mockup.provider_failed provider=gemini model=%s status=%s",
                settings.image_model, exc.code,
            )
            failure = _gemini_failure(exc)
        except (httpx.RequestError, OSError) as exc:
            logger.warning("mockup.provider_unreachable provider=gemini error=%s", type(exc).__name__)
            failure = "The backend couldn't reach Gemini. Check the connection and try again."
        except (RuntimeError, ValueError) as exc:
            logger.warning("mockup.provider_failed provider=gemini error=%s", type(exc).__name__)
            failure = "Gemini couldn't process the image request. Try another venue photo or reference."
    raise ConceptGenerationError(failure)


def _trace_concept_inputs(inputs: dict) -> dict:
    """Never put the venue photo bytes in a trace; record only that one was supplied."""
    request = inputs.get("request")
    return {
        "session_id": str(inputs.get("session_id")),
        "reference_ids": [str(x) for x in getattr(request, "reference_ids", [])],
        "vision": request.vision.model_dump() if request is not None else {},
        "has_venue_photo": bool(getattr(request, "venue_photo_base64", None)),
    }


def _trace_created_concept(concept: Any) -> dict:
    return {
        "concept_id": str(getattr(concept, "concept_id", "")),
        "status": getattr(concept, "status", ""),
        "placeholder": getattr(concept, "placeholder", False),
    }


@traceable(
    run_type="tool",
    name="image_generation_create_concept",
    process_inputs=_trace_concept_inputs,
    process_outputs=_trace_created_concept,
)
def create_concept(
    florist_id: UUID, session_id: UUID, request: ConceptRequest,
    *, submission_details: FloristSubmissionDetails | None = None,
) -> Concept:
    client = get_client()
    unique_refs = list(dict.fromkeys(request.reference_ids))
    photo = (
        _venue_photo(request.venue_photo_base64) if request.venue_photo_base64 is not None else None
    )
    venue_path = None
    if photo is not None:
        photo_digest = hashlib.sha256(photo).hexdigest()[:16]
        venue_path = f"{session_id}/{request.request_id}-venue-{photo_digest}.jpg"
    existing_query = (
        client.table("concepts")
        .select("*")
        .eq("session_id", str(session_id))
        .eq("request_id", str(request.request_id))
        .limit(1)
    )
    submission_snapshot = (
        submission_details.model_dump(mode="json", exclude={"chat_history"})
        if submission_details is not None else None
    )

    def existing_concept(row: dict) -> Concept:
        saved_details = row.get("submission_details")
        # Repeating a submission keeps the chat snapshot saved by the first successful request.
        saved_snapshot = (
            FloristSubmissionDetails.model_validate(saved_details).model_dump(
                mode="json", exclude={"chat_history"},
            )
            if saved_details is not None else None
        )
        if (
            Vision.model_validate(row["vision"]) != request.vision
            or row["reference_ids"] != [str(ref) for ref in unique_refs]
            or row.get("venue_photo_path") != venue_path
            or saved_snapshot != submission_snapshot
        ):
            raise ConceptConflictError(
                "This request_id already exists with different vision, references, or submission details."
            )
        return concept_display(session_id, row)

    existing = existing_query.execute()
    if existing.data:
        return existing_concept(existing.data[0])

    if submission_details:
        pending = (
            client.table("concepts").select("id")
            .eq("session_id", str(session_id)).eq("review_status", "pending_review")
            .not_.is_("submission_details", "null").limit(1).execute()
        )
        if pending.data:
            raise ConceptConflictError("Your vision board is already waiting for florist review.")

    # Cost guardrail, enforced in code: a repeat of a finished request returns above;
    # only brand-new generations count against the per-session cap.
    if count_concepts(session_id) >= MAX_CONCEPTS_PER_SESSION:
        log_guardrail_event(session_id, "concept_cap_blocked", "concept_cap_reached")
        raise ConceptValidationError(
            f"Concept limit reached ({MAX_CONCEPTS_PER_SESSION} per session)."
        )

    if not 1 <= len(unique_refs) <= 3:
        raise ConceptValidationError("Select between 1 and 3 reference photos.")

    allowed = seen_item_ids(session_id)
    if not set(unique_refs).issubset(allowed):
        raise ConceptValidationError(
            "References must come from portfolio photos already shown or pinned in this session."
        )

    rows = get_portfolio_rows(unique_refs, florist_id)
    if len(rows) != len(unique_refs):
        raise ConceptValidationError("One or more references are not approved for this florist.")

    florist = (
        client.table("florists")
        .select("style_summary")
        .eq("id", str(florist_id))
        .limit(1)
        .execute()
    )
    style = (florist.data[0].get("style_summary") if florist.data else "") or ""

    ref_images: list[tuple[bytes, str]] = [(photo, "image/jpeg")] if photo is not None else []
    captions: list[str] = []
    rows_by_id = {UUID(str(row["id"])): row for row in rows}
    for item_id in unique_refs:
        row = rows_by_id[item_id]
        path = row.get("object_path") or row.get("image_url")
        data = download_bytes(PORTFOLIO_BUCKET, path)
        mime = "image/jpeg"
        if str(path).lower().endswith(".png"):
            mime = "image/png"
        elif str(path).lower().endswith(".webp"):
            mime = "image/webp"
        ref_images.append((data, mime))
        captions.append(row.get("ai_description") or "")

    prompt = (
        "Create a wedding floral concept image as inspiration only, not an exact product promise. "
        "Match the florist's style traits for shape, spacing, and texture from the reference photos. "
        f"Florist style: {style}. "
        f"Confirmed client vision: {json.dumps(request.vision.model_dump())}. "
        f"Reference captions: {json.dumps(captions)}. "
        "Label visually as a conceptual mockup."
    )
    if photo is not None:
        prompt = (
            "Edit the first image, which is the client's actual venue. Preserve its architecture, "
            "layout, lighting, and camera angle. Place the requested flowers at realistic scale "
            "and use the remaining images only as floral style references. " + prompt
        )

    draft = estimate_pricing(request.vision, submission_details.needed_items) if submission_details else None
    try:
        image_bytes, model_used = _generate_with_refs(prompt, ref_images)
    except ConceptGenerationError:
        if photo is not None or submission_details is not None:
            raise
        image_bytes = _placeholder_png(request)
        model_used = settings.openai_image_model if openai_enabled() else settings.image_model
        model_used = f"{model_used}+placeholder"
    else:
        try:
            with Image.open(io.BytesIO(image_bytes)) as image:
                output = io.BytesIO()
                image.save(output, format="PNG")
                image_bytes = output.getvalue()
        except OSError as exc:
            raise ConceptGenerationError("The image model returned an invalid image. Try again.") from exc

    concept_id = uuid4()
    digest = hashlib.sha256(image_bytes).hexdigest()[:16]
    object_path = f"{session_id}/{request.request_id}-{digest}.png"
    if photo is not None and venue_path is not None:
        upload_bytes(CONCEPTS_BUCKET, venue_path, photo, "image/jpeg")
    upload_bytes(CONCEPTS_BUCKET, object_path, image_bytes, "image/png")

    payload = {
        "id": str(concept_id),
        "session_id": str(session_id),
        "request_id": str(request.request_id),
        "vision": request.vision.model_dump(),
        "reference_ids": [str(x) for x in unique_refs],
        "object_path": object_path,
        "model": model_used,
        "venue_photo_path": venue_path,
    }
    if submission_details and draft:
        payload["submission_details"] = submission_details.model_dump(mode="json")
        payload["draft_estimate"] = draft.model_dump(mode="json")
    try:
        result = client.table("concepts").upsert(
            payload, on_conflict="session_id,request_id", ignore_duplicates=True,
        ).execute()
    except PostgrestError as exc:
        if exc.code == "23505" and "concepts_one_pending_submission_idx" in exc.message:
            raise ConceptConflictError("Your vision board is already waiting for florist review.") from exc
        raise
    if not result.data:
        return existing_concept(existing_query.execute().data[0])
    if submission_details:
        log_guardrail_event(session_id, "vision_board_submitted", f"{len(unique_refs)} selected photos")
    logger.info("mockup.pending_review session=%s concept=%s", session_id, concept_id)
    return concept_display(session_id, result.data[0])
