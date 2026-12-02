"""A. Search approved portfolio captions with the same text encoder used at import."""
from __future__ import annotations

from uuid import UUID

from app.config import settings
from app.contracts import PortfolioMatch
from app.db import PORTFOLIO_BUCKET, get_client, rpc, signed_url
from app.gemini_client import embed_values

# Cosine distance threshold; lower is closer. Tuned for local demo relevance.
WEAK_MATCH_DISTANCE = 0.55


def embed_text(text: str) -> list[float]:
    """Use EMBEDDING_MODEL for reviewed captions and search queries. Validate 1536 dimensions."""
    return embed_values(text)


def search_portfolio(florist_id: UUID, query: str, limit: int = 3) -> list[PortfolioMatch]:
    """Embed query, rank approved rows within florist scope by cosine similarity,
    discard weak matches and sign the private object paths for browser display.
    """
    vector = embed_text(query)
    rows = rpc(
        "match_portfolio_items",
        {
            "p_florist_id": str(florist_id),
            "query_embedding": vector,
            "match_count": limit,
        },
    ) or []
    matches: list[PortfolioMatch] = []
    for row in rows:
        distance = float(row.get("distance") or 1.0)
        if distance > WEAK_MATCH_DISTANCE:
            continue
        object_path = row.get("object_path") or ""
        if not object_path:
            continue
        matches.append(
            PortfolioMatch(
                item_id=UUID(str(row["id"])),
                caption=row.get("caption") or "",
                display_url=signed_url(PORTFOLIO_BUCKET, object_path),
            )
        )
    return matches


def get_portfolio_rows(item_ids: list[UUID], florist_id: UUID) -> list[dict]:
    if not item_ids:
        return []
    result = (
        get_client()
        .table("portfolio_items")
        .select("id,ai_description,object_path,image_url,florist_id")
        .eq("florist_id", str(florist_id))
        .in_("id", [str(i) for i in item_ids])
        .execute()
    )
    return list(result.data or [])


def matches_for_ids(item_ids: list[UUID], florist_id: UUID) -> list[PortfolioMatch]:
    rows = get_portfolio_rows(item_ids, florist_id)
    by_id = {UUID(str(row["id"])): row for row in rows}
    matches: list[PortfolioMatch] = []
    for item_id in item_ids:
        row = by_id.get(item_id)
        if not row:
            continue
        path = row.get("object_path") or row.get("image_url")
        if not path:
            continue
        matches.append(
            PortfolioMatch(
                item_id=item_id,
                caption=row.get("ai_description") or "",
                display_url=signed_url(PORTFOLIO_BUCKET, path),
            )
        )
    return matches


def embedding_model_id() -> str:
    return settings.embedding_model
