"""OpenAI client for chat and image generation when OPENAI_API_KEY is set."""
from __future__ import annotations

from functools import lru_cache

from openai import OpenAI

from app.config import settings


@lru_cache(maxsize=1)
def get_openai() -> OpenAI:
    if not settings.openai_api_key:
        raise RuntimeError("OPENAI_API_KEY is required")
    return OpenAI(api_key=settings.openai_api_key)


def openai_enabled() -> bool:
    return bool(settings.openai_api_key)
