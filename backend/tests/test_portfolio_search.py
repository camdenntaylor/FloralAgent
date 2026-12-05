from uuid import UUID

from app.agent import live_runner
from app.contracts import Vision
from app.services import portfolio

FLORIST_ID = UUID("00000000-0000-0000-0000-000000000001")


def test_search_tool_preserves_explicit_colors_when_model_rewrites_query(monkeypatch):
    def search(florist_id, query, limit, *, colors):
        assert florist_id == FLORIST_ID
        assert query == "loose garden wedding centerpieces"
        assert colors == ["blue", "yellow"]
        return []

    monkeypatch.setattr(live_runner, "search_portfolio", search)
    result, _ = live_runner._run_tool(
        "search_portfolio",
        {"query": "loose garden wedding centerpieces"},
        FLORIST_ID,
        "Blue and yellow, loose garden",
        Vision(),
        [],
    )
    assert result["matches"] == []


def test_portfolio_passes_required_tags_to_search_rpc(monkeypatch):
    monkeypatch.setattr(portfolio, "embed_text", lambda query: [1.0])

    def match(name, params):
        assert name == "match_portfolio_items"
        assert params["required_colors"] == ["ivory", "blue"]
        assert params["match_count"] == 2 * portfolio.CANDIDATE_MULTIPLIER
        return []

    monkeypatch.setattr(portfolio, "rpc", match)
    assert portfolio.search_portfolio(FLORIST_ID, "White, ivory and blue", limit=2) == []


def _rows(*items):
    return [
        {
            "id": f"00000000-0000-0000-0000-{index:012d}",
            "caption": caption,
            "object_path": f"florist/{index}.jpg",
            "distance": distance,
        }
        for index, (caption, distance) in enumerate(items, start=1)
    ]


def _stub_search(monkeypatch, rows):
    monkeypatch.setattr(portfolio, "embed_text", lambda query: [1.0])
    monkeypatch.setattr(portfolio, "rpc", lambda name, params: rows)
    monkeypatch.setattr(portfolio, "signed_url", lambda bucket, path: f"signed://{path}")


def test_search_returns_one_photo_per_distinct_caption(monkeypatch):
    _stub_search(
        monkeypatch,
        _rows(
            ("Loose garden centerpiece", 0.10),
            ("loose  garden  centerpiece", 0.11),  # same caption, different spacing and case
            ("Loose garden centerpiece", 0.12),
            ("Ivory arch with greenery", 0.20),
            ("Pink bridal bouquet", 0.30),
        ),
    )
    matches = portfolio.search_portfolio(FLORIST_ID, "garden centerpiece", limit=3)
    assert [match.caption for match in matches] == [
        "Loose garden centerpiece",
        "Ivory arch with greenery",
        "Pink bridal bouquet",
    ]
    assert len({match.item_id for match in matches}) == 3


def test_search_still_drops_weak_matches_after_dedupe(monkeypatch):
    _stub_search(
        monkeypatch,
        _rows(
            ("Loose garden centerpiece", 0.10),
            ("Loose garden centerpiece", 0.11),
            ("Unrelated photo", portfolio.WEAK_MATCH_DISTANCE + 0.1),
        ),
    )
    matches = portfolio.search_portfolio(FLORIST_ID, "garden centerpiece", limit=3)
    assert [match.caption for match in matches] == ["Loose garden centerpiece"]


def test_search_with_colors_dedupes_but_keeps_distant_matches(monkeypatch):
    _stub_search(
        monkeypatch,
        _rows(
            ("Blue and yellow bouquet", 0.80),
            ("Blue and yellow bouquet", 0.81),
            ("Yellow and blue table garland", 0.90),
        ),
    )
    matches = portfolio.search_portfolio(FLORIST_ID, "blue and yellow", limit=3)
    assert [match.caption for match in matches] == [
        "Blue and yellow bouquet",
        "Yellow and blue table garland",
    ]


def test_rank_matches_respects_custom_max_distance():
    rows = _rows(("Near", 0.20), ("Middle", 0.40), ("Far", 0.60))
    assert [r["caption"] for r in portfolio.rank_matches(rows, [], 3, 0.25)] == ["Near"]
    assert [r["caption"] for r in portfolio.rank_matches(rows, [], 3, 0.45)] == ["Near", "Middle"]
    assert len(portfolio.rank_matches(rows, [], 3, 0.70)) == 3


def test_rank_matches_ignores_cutoff_with_colors_and_skips_rows_without_image():
    rows = _rows(("Blue bouquet", 0.90), ("No image", 0.91), ("Blue arch", 0.95))
    rows[1]["object_path"] = ""
    picked = portfolio.rank_matches(rows, ["blue"], 3, 0.10)
    assert [r["caption"] for r in picked] == ["Blue bouquet", "Blue arch"]


def test_rank_matches_full_color_match_skips_cutoff_but_partial_does_not():
    rows = _rows(("All three", 0.90), ("Two of three, close", 0.40), ("Two of three, far", 0.80), ("One of three", 0.45))
    for row, overlap in zip(rows, [3, 2, 2, 1], strict=True):
        row["color_overlap"] = overlap
    picked = portfolio.rank_matches(rows, ["peach", "blush", "ivory"], 4, 0.55)
    assert [r["caption"] for r in picked] == ["All three", "Two of three, close", "One of three"]


def test_rank_matches_partial_colors_returns_close_photos_instead_of_nothing():
    rows = _rows(("Peach and ivory centerpiece", 0.35), ("Peach and ivory arch", 0.38))
    for row in rows:
        row["color_overlap"] = 2
    picked = portfolio.rank_matches(rows, ["peach", "blush", "ivory"], 3, 0.55)
    assert len(picked) == 2
