"""Opt-in LangSmith tracing for the agent, its tools, and the approval gates.

Tracing is on only when LANGSMITH_TRACING=true AND LANGSMITH_API_KEY is set in `.env`. With no
key (teammates, tests, CI) `traceable` returns the function unchanged, so behavior is identical.

Why this module exists: `Settings` reads `.env` but does not export it to `os.environ`, and the
LangSmith SDK reads only `os.environ`. `_configure` bridges the two before any traced call.
"""
from __future__ import annotations

import logging
import os
import sys
from collections.abc import Callable
from typing import Any
from uuid import UUID

from app.config import settings

logger = logging.getLogger(__name__)
MAX_TEXT = 600  # long client text is truncated in traces


def tracing_enabled() -> bool:
    """True when the settings ask for tracing. Never true while pytest is running."""
    return bool(
        settings.langsmith_tracing
        and settings.langsmith_api_key.strip()
        and "pytest" not in sys.modules
    )


def _configure() -> bool:
    if not tracing_enabled():
        return False
    os.environ["LANGSMITH_TRACING"] = "true"
    os.environ["LANGSMITH_API_KEY"] = settings.langsmith_api_key.strip()
    os.environ["LANGSMITH_PROJECT"] = settings.langsmith_project.strip() or "floral-agent"
    return True


ENABLED = _configure()


def traceable(**options: Any) -> Callable[[Callable], Callable]:
    """`langsmith.traceable` when tracing is on, otherwise a decorator that changes nothing."""
    if not ENABLED:
        return lambda fn: fn
    from langsmith import traceable as _traceable

    return _traceable(**options)


def tag_run(**metadata: Any) -> None:
    """Attach metadata (for example `session_id`, which LangSmith uses to group a thread)."""
    if not ENABLED:
        return
    try:
        from langsmith.run_helpers import get_current_run_tree

        run = get_current_run_tree()
        if run is not None:
            run.metadata.update(
                {k: str(v) if isinstance(v, UUID) else v for k, v in metadata.items()}
            )
    except Exception as exc:  # noqa: BLE001 - tracing must never break a request
        logger.debug("tag_run skipped: %s", type(exc).__name__)


def clip(text: Any, limit: int = MAX_TEXT) -> str:
    value = str(text or "")
    return value if len(value) <= limit else value[:limit] + "..."
