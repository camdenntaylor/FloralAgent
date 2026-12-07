"""Tracing is opt-in and must never change behavior or leak private data into traces."""
from __future__ import annotations

import os
from types import SimpleNamespace
from uuid import uuid4

from app import tracing
from app.agent import live_runner
from app.config import settings
from app.contracts import ConceptRequest, Vision
from app.services import mockups


def test_traceable_changes_nothing_when_tracing_is_off():
    def sample(x):
        return x + 1

    assert tracing.ENABLED is False
    assert tracing.traceable(run_type="tool", name="x")(sample) is sample
    tracing.tag_run(session_id=uuid4())  # a no-op, must not raise


def test_tracing_is_never_enabled_under_pytest_even_with_a_key(monkeypatch):
    monkeypatch.setattr(settings, "langsmith_tracing", True)
    monkeypatch.setattr(settings, "langsmith_api_key", "lsv2_test_key")
    assert tracing.tracing_enabled() is False


def test_configure_bridges_settings_into_the_environment(monkeypatch):
    for name in ("LANGSMITH_TRACING", "LANGSMITH_API_KEY", "LANGSMITH_PROJECT"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(tracing, "tracing_enabled", lambda: True)
    monkeypatch.setattr(settings, "langsmith_api_key", " lsv2_test_key ")
    monkeypatch.setattr(settings, "langsmith_project", "")
    assert tracing._configure() is True
    assert os.environ["LANGSMITH_TRACING"] == "true"
    assert os.environ["LANGSMITH_API_KEY"] == "lsv2_test_key"
    assert os.environ["LANGSMITH_PROJECT"] == "floral-agent"
    # monkeypatch.delenv registered the originals, so the environment is restored afterwards


def test_configure_does_nothing_when_off(monkeypatch):
    monkeypatch.delenv("LANGSMITH_API_KEY", raising=False)
    monkeypatch.setattr(tracing, "tracing_enabled", lambda: False)
    assert tracing._configure() is False
    assert "LANGSMITH_API_KEY" not in os.environ


def test_turn_trace_keeps_intake_details_out():
    inputs = {
        "message": "x" * 5000,
        "history": [object(), object()],
        "session_id": uuid4(),
        "intake": SimpleNamespace(client_name="Pat Smith", client_email="pat@example.com"),
    }
    traced = live_runner._trace_turn_inputs(inputs)
    assert "Pat Smith" not in str(traced) and "pat@example.com" not in str(traced)
    assert traced["history_messages"] == 2
    assert len(traced["message"]) < 700  # clipped


def test_concept_trace_never_includes_venue_photo_bytes():
    request = ConceptRequest(
        vision=Vision(venue="Barn"),
        reference_ids=[uuid4()],
        request_id=uuid4(),
        venue_photo_base64="QUJD" * 1000,
    )
    traced = mockups._trace_concept_inputs(
        {"florist_id": uuid4(), "session_id": uuid4(), "request": request}
    )
    assert traced["has_venue_photo"] is True
    assert "QUJD" not in str(traced)


def test_tool_trace_records_tool_name_and_result_not_internal_state():
    assert live_runner._trace_tool_inputs(
        {"name": "search_portfolio", "args": {"query": "airy"}, "florist_id": uuid4()}
    ) == {"tool": "search_portfolio", "args": {"query": "airy"}}
    blocked = {"ok": False, "codes": ["incomplete_vision"]}
    assert live_runner._trace_tool_outputs((blocked, Vision())) == blocked


def test_llm_trace_reports_text_tool_calls_and_token_usage():
    part_text = SimpleNamespace(text="hello", function_call=None)
    part_call = SimpleNamespace(
        text=None, function_call=SimpleNamespace(name="search_portfolio", args={"query": "q"})
    )
    response = SimpleNamespace(
        candidates=[SimpleNamespace(content=SimpleNamespace(parts=[part_text, part_call]))],
        model_version="gemini-test",
        usage_metadata=SimpleNamespace(
            prompt_token_count=10, candidates_token_count=4, total_token_count=14
        ),
    )
    traced = live_runner._trace_llm_outputs(response)
    assert traced["text"] == "hello"
    assert traced["tool_calls"] == [{"name": "search_portfolio", "args": {"query": "q"}}]
    assert traced["usage_metadata"] == {"input_tokens": 10, "output_tokens": 4, "total_tokens": 14}
    # A response with nothing in it must not raise.
    empty = live_runner._trace_llm_outputs(SimpleNamespace(candidates=[], usage_metadata=None))
    assert empty["usage_metadata"]["total_tokens"] == 0
