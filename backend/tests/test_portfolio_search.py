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
        assert params["match_count"] == 2
        return []

    monkeypatch.setattr(portfolio, "rpc", match)
    assert portfolio.search_portfolio(FLORIST_ID, "White, ivory and blue", limit=2) == []
