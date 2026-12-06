"""Simple text-to-image call for the Nano Banana tryout page."""
from __future__ import annotations

import base64
import logging

from google.genai import types
from google.genai.errors import APIError

from app.config import settings
from app.gemini_client import get_genai

logger = logging.getLogger(__name__)


class ImageGenError(Exception):
    pass


def _image_bytes(data: bytes | str) -> bytes:
    if isinstance(data, str):
        return base64.b64decode(data)
    return bytes(data)


def generate_arrangement_image(prompt: str) -> tuple[bytes, str]:
    if not settings.gemini_api_key:
        raise ImageGenError("Add your Gemini API key to GEMINI_API_KEY in .env, then restart the API.")

    client = get_genai()
    try:
        response = client.models.generate_content(
            model=settings.nano_banana_model,
            contents=prompt,
            config=types.GenerateContentConfig(
                response_modalities=["IMAGE"],
                image_config=types.ImageConfig(aspect_ratio="1:1"),
            ),
        )
    except APIError as exc:
        logger.warning("Nano Banana request failed: %s %s", getattr(exc, "code", ""), exc)
        raise ImageGenError(
            "Gemini could not generate an image. Check GEMINI_API_KEY and NANO_BANANA_MODEL, then try again."
        ) from exc

    for candidate in response.candidates or []:
        parts = candidate.content.parts if candidate.content else []
        for part in parts or []:
            inline = getattr(part, "inline_data", None)
            if not inline or not inline.data:
                continue
            mime = getattr(inline, "mime_type", None) or "image/png"
            return _image_bytes(inline.data), mime

    raise ImageGenError("Gemini did not return an image. Try describing the arrangement again.")


def as_data_url(image_bytes: bytes, mime_type: str) -> str:
    encoded = base64.b64encode(image_bytes).decode("ascii")
    return f"data:{mime_type};base64,{encoded}"
