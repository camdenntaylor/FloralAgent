"""C. Generate from the confirmed client vision and the florist's actual images."""
from __future__ import annotations

import asyncio
import base64
import hashlib
import io
import json
from uuid import UUID, uuid4

from google.genai import types
from google.genai.errors import APIError, ClientError
from openai import APIError as OpenAIAPIError
from openai import OpenAIError
from PIL import Image, ImageDraw, ImageFont

from app.config import settings
from app.contracts import Concept, ConceptRequest
from app.db import (
    CONCEPTS_BUCKET,
    PORTFOLIO_BUCKET,
    download_bytes,
    get_client,
    signed_url,
    upload_bytes,
)
from app.gemini_client import get_genai
from app.openai_client import get_openai, openai_enabled
from app.services.portfolio import get_portfolio_rows
from app.services.sessions import (
    MAX_CONCEPTS_PER_SESSION,
    count_concepts,
    log_guardrail_event,
    seen_item_ids,
)


class ConceptConflictError(Exception):
    pass


class ConceptValidationError(Exception):
    pass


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
    # Prefer edit against the first approved reference when the Images API supports it.
    if images:
        data, mime = images[0]
        suffix = ".png" if "png" in mime else ".jpg"
        try:
            result = client.images.edit(
                model=settings.openai_image_model,
                image=(io.BytesIO(data), f"reference{suffix}"),
                prompt=prompt,
                size="1024x1024",
            )
            b64 = result.data[0].b64_json if result.data else None
            if b64:
                return base64.b64decode(b64)
        except (OpenAIError, OpenAIAPIError, OSError, ValueError) as exc:
            print(f"[mockups] openai edit skipped: {exc}")
    result = client.images.generate(
        model=settings.openai_image_model,
        prompt=prompt,
        size="1024x1024",
    )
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
        config=types.GenerateContentConfig(response_modalities=["TEXT", "IMAGE"]),
    )
    for candidate in response.candidates or []:
        for part in candidate.content.parts if candidate.content else []:
            inline = getattr(part, "inline_data", None)
            if inline and inline.data:
                return bytes(inline.data)
    return None


def _generate_with_refs(prompt: str, images: list[tuple[bytes, str]]) -> tuple[bytes | None, str]:
    if openai_enabled():
        try:
            image = _generate_with_openai(prompt, images)
            if image:
                return image, settings.openai_image_model
        except (OpenAIError, OpenAIAPIError, OSError, ValueError) as exc:
            print(f"[mockups] openai image failed: {exc}")
    if settings.gemini_api_key:
        try:
            image = _generate_with_gemini(prompt, images)
            if image:
                return image, settings.image_model
        except (APIError, ClientError, OSError, RuntimeError, ValueError) as exc:
            print(f"[mockups] gemini image failed: {exc}")
    return None, settings.openai_image_model if openai_enabled() else settings.image_model


async def create_concept(
    florist_id: UUID, session_id: UUID, request: ConceptRequest,
) -> Concept:
    client = get_client()
    existing = (
        client.table("concepts")
        .select("*")
        .eq("session_id", str(session_id))
        .eq("request_id", str(request.request_id))
        .limit(1)
        .execute()
    )
    if existing.data:
        row = existing.data[0]
        same_vision = row.get("vision") == request.vision.model_dump()
        same_refs = [str(x) for x in (row.get("reference_ids") or [])] == [
            str(x) for x in request.reference_ids
        ]
        if not (same_vision and same_refs):
            raise ConceptConflictError(
                "This request_id already exists with different vision or references."
            )
        return Concept(
            concept_id=UUID(str(row["id"])),
            display_url=signed_url(CONCEPTS_BUCKET, row["object_path"]),
            vision=request.vision,
            reference_ids=request.reference_ids,
            placeholder=str(row.get("model") or "").endswith("+placeholder"),
        )

    # Cost guardrail, enforced in code: a repeat of a finished request returns above;
    # only brand-new generations count against the per-session cap.
    if count_concepts(session_id) >= MAX_CONCEPTS_PER_SESSION:
        log_guardrail_event(session_id, "concept_cap_blocked", "concept_cap_reached")
        raise ConceptValidationError(
            f"Concept limit reached ({MAX_CONCEPTS_PER_SESSION} per session)."
        )

    unique_refs = list(dict.fromkeys(request.reference_ids))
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

    ref_images: list[tuple[bytes, str]] = []
    captions: list[str] = []
    for row in rows:
        path = row.get("object_path") or row.get("image_url")
        data = download_bytes(PORTFOLIO_BUCKET, path)
        mime = "image/jpeg"
        if str(path).lower().endswith(".png"):
            mime = "image/png"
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

    # The image SDK calls block; keep them off the event loop so other requests keep flowing.
    image_bytes, model_used = await asyncio.to_thread(_generate_with_refs, prompt, ref_images)
    placeholder = image_bytes is None
    if image_bytes is None:
        image_bytes = _placeholder_png(request)
        model_used = f"{model_used}+placeholder"

    concept_id = uuid4()
    digest = hashlib.sha256(image_bytes).hexdigest()[:16]
    object_path = f"{session_id}/{request.request_id}-{digest}.png"
    upload_bytes(CONCEPTS_BUCKET, object_path, image_bytes, "image/png")

    client.table("concepts").insert(
        {
            "id": str(concept_id),
            "session_id": str(session_id),
            "request_id": str(request.request_id),
            "vision": request.vision.model_dump(),
            "reference_ids": [str(x) for x in unique_refs],
            "object_path": object_path,
            "model": model_used,
        }
    ).execute()

    return Concept(
        concept_id=concept_id,
        display_url=signed_url(CONCEPTS_BUCKET, object_path),
        vision=request.vision,
        reference_ids=unique_refs,
        placeholder=placeholder,
    )
