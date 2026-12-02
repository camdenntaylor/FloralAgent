"""Shared Google GenAI client for chat, embeddings, and image generation."""
from __future__ import annotations

from functools import lru_cache

from google import genai
from google.genai import types

from app.config import settings


@lru_cache(maxsize=1)
def get_genai() -> genai.Client:
    if not settings.gemini_api_key:
        raise RuntimeError("GEMINI_API_KEY is required")
    return genai.Client(
        api_key=settings.gemini_api_key,
        http_options=types.HttpOptions(
            retry_options=types.HttpRetryOptions(attempts=1, initial_delay=0.5, max_delay=2.0)
        ),
    )


def embed_values(text: str) -> list[float]:
    client = get_genai()
    result = client.models.embed_content(
        model=settings.embedding_model,
        contents=text,
        config=types.EmbedContentConfig(output_dimensionality=settings.embedding_dimensions),
    )
    embeddings = getattr(result, "embeddings", None) or []
    if not embeddings:
        raise RuntimeError("Embedding response contained no vectors")
    values = list(embeddings[0].values)
    if len(values) != settings.embedding_dimensions:
        raise RuntimeError(
            f"Expected {settings.embedding_dimensions}-d embedding, got {len(values)}"
        )
    return values
