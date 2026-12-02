"""Supabase service-role client helpers for live mode."""
from __future__ import annotations

from functools import lru_cache
from typing import Any

from supabase import Client, create_client

from app.config import settings

PORTFOLIO_BUCKET = "portfolio"
CONCEPTS_BUCKET = "concepts"
BRIEFS_BUCKET = "briefs"


@lru_cache(maxsize=1)
def get_client() -> Client:
    if not settings.supabase_service_role_key:
        raise RuntimeError("SUPABASE_SERVICE_ROLE_KEY is required for database access")
    return create_client(settings.supabase_url, settings.supabase_service_role_key)


def signed_url(bucket: str, object_path: str, expires_in: int | None = None) -> str:
    ttl = expires_in if expires_in is not None else settings.signed_url_ttl_seconds
    result = get_client().storage.from_(bucket).create_signed_url(object_path, ttl)
    if isinstance(result, dict):
        url = result.get("signedURL") or result.get("signedUrl") or result.get("signed_url")
        if url:
            return str(url)
    raise RuntimeError(f"Could not sign storage object {bucket}/{object_path}")


def upload_bytes(bucket: str, object_path: str, data: bytes, content_type: str) -> None:
    get_client().storage.from_(bucket).upload(
        object_path,
        data,
        file_options={"content-type": content_type, "upsert": "true"},
    )


def download_bytes(bucket: str, object_path: str) -> bytes:
    return get_client().storage.from_(bucket).download(object_path)


def rpc(name: str, params: dict[str, Any]) -> Any:
    return get_client().rpc(name, params).execute().data
