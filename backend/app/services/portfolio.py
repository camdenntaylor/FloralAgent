"""A. Search approved portfolio captions with the same text encoder used at import."""
from __future__ import annotations

import re
from uuid import UUID

from app.config import settings
from app.contracts import PortfolioMatch
from app.db import PORTFOLIO_BUCKET, get_client, rpc, signed_url
from app.gemini_client import embed_values

# Cosine distance threshold; lower is closer. Tuned for local demo relevance.
WEAK_MATCH_DISTANCE = 0.55
# Drop weaker results trailing far behind the best one; None disables. Tuned in docs/RETRIEVAL_EVAL.md.
RELATIVE_MARGIN: float | None = None
# Ask the database for this many times the requested results so duplicates can be dropped.
CANDIDATE_MULTIPLIER = 5
_COLOR_NAMES = {
    "blue": "blue", "blush": "blush", "burgundy": "burgundy", "coral": "coral",
    "green": "green", "ivory": "ivory", "lavender": "lavender", "orange": "orange",
    "peach": "peach", "pink": "pink", "red": "red", "yellow": "yellow",
    "cream": "ivory", "white": "ivory",
}
_COLOR_PATTERN = re.compile(r"\b(" + "|".join(_COLOR_NAMES) + r")\b", re.IGNORECASE)


def palette_from_text(text: str) -> list[str]:
    return list(dict.fromkeys(_COLOR_NAMES[match.lower()] for match in _COLOR_PATTERN.findall(text)))


def _caption_key(caption: str) -> str:
    return " ".join(caption.lower().split())


def embed_text(text: str) -> list[float]:
    """Use EMBEDDING_MODEL for reviewed captions and search queries. Validate 1536 dimensions."""
    return embed_values(text)


def rank_matches(
    rows: list[dict],
    colors: list[str],
    limit: int,
    max_distance: float,
    relative_margin: float | None = None,
) -> list[dict]:
    """Pick the rows to show from distance-ordered candidates (pure, no I/O).

    Drops photos farther than ``max_distance``, drops rows without an image, and keeps only
    the first photo for each distinct caption. A photo that carries every requested color
    skips the distance check, because the color match is strong evidence on its own. A photo
    that carries only some of the requested colors must also be semantically close. Rows
    arrive ordered by color overlap, then distance. When ``relative_margin`` is set, photos
    farther than the best candidate's distance plus the margin are dropped too, so weak
    results do not pad the list behind a strong first result. Shared with
    scripts/eval_retrieval.py so the evaluation uses exactly the production selection logic.
    """
    selected: list[dict] = []
    seen_captions: set[str] = set()
    distances = [float(r["distance"]) for r in rows if r.get("distance") is not None]
    best = min(distances) if distances else None
    for row in rows:
        if len(selected) >= limit:
            break
        distance = row.get("distance")
        overlap = row.get("color_overlap", len(colors))
        full_color_match = bool(colors) and overlap >= len(colors)
        if not full_color_match and (distance is None or float(distance) > max_distance):
            continue
        if (
            not full_color_match
            and relative_margin is not None
            and best is not None
            and float(distance) > best + relative_margin
        ):
            continue
        if not row.get("object_path"):
            continue
        caption_key = _caption_key(row.get("caption") or "")
        if caption_key and caption_key in seen_captions:
            continue
        seen_captions.add(caption_key)
        selected.append(row)
    return selected


def search_portfolio(
    florist_id: UUID, query: str, limit: int = 3, *, colors: list[str] | None = None
) -> list[PortfolioMatch]:
    """Rank by how many requested colors a photo carries, then by cosine similarity.

    Requesting several colors no longer requires all of them on one photo: photos with every
    color come first, then photos with some of them if they are also semantically close.

    Photos that share a caption score identically, so a plain top-N search can return the
    same description several times. Fetch extra candidates and keep one photo per distinct
    caption, in ranked order, until ``limit`` results are collected.
    """
    colors = palette_from_text(query) if colors is None else colors
    vector = embed_text(query)
    rows = rpc(
        "match_portfolio_items",
        {
            "p_florist_id": str(florist_id),
            "query_embedding": vector,
            "match_count": max(limit, 1) * CANDIDATE_MULTIPLIER,
            "required_colors": colors,
        },
    ) or []
    return [
        PortfolioMatch(
            item_id=UUID(str(row["id"])),
            caption=row.get("caption") or "",
            display_url=signed_url(PORTFOLIO_BUCKET, row["object_path"]),
        )
        for row in rank_matches(rows, colors, limit, WEAK_MATCH_DISTANCE, RELATIVE_MARGIN)
    ]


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
