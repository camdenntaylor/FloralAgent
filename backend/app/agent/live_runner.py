"""B. Live retrieval-grounded chat turn for APP_MODE=live."""
from __future__ import annotations

import asyncio
import json
import logging
import re
from typing import Any
from uuid import UUID

import httpx
from google.genai import types
from google.genai.errors import APIError

from app.agent.system_prompt import SYSTEM_PROMPT
from app.config import settings
from app.contracts import GroundedTurn, Vision
from app.db import get_client
from app.gemini_client import get_genai
from app.models import Intake, Message
from app.openai_client import get_openai, openai_enabled
from app.services.portfolio import matches_for_ids, palette_from_text, search_portfolio
from app.services.proposals import ProposalBlocked, create_proposal
from app.tracing import clip, tag_run, traceable

logger = logging.getLogger(__name__)
MAX_TOOL_ROUNDS = 3
GEMINI_REQUEST_TIMEOUT_MS = 10_000
GEMINI_TURN_TIMEOUT_SECONDS = 30
CHAT_FALLBACKS = ("gemini-3.5-flash-lite", "gemini-3.8-flash")

PROPOSE_DESCRIPTION = (
    "Suggest generating one AI concept image. This only PROPOSES: nothing is generated until "
    "the client approves a confirm card. Call it only when the client asked for a concept image "
    "and the vision already has a palette and an arrangement. Pass 1 to 3 item_ids you already "
    "got from search_portfolio. The current vision is used automatically."
)

OPENAI_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "search_portfolio",
            "description": "Search this florist's approved portfolio for style examples.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Natural language description of the desired look.",
                    },
                    "limit": {"type": "integer"},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "update_vision",
            "description": "Update the shared vision board from clarified preferences.",
            "parameters": {
                "type": "object",
                "properties": {
                    "venue": {"type": "string"},
                    "palette": {"type": "array", "items": {"type": "string"}},
                    "flowers": {"type": "array", "items": {"type": "string"}},
                    "arrangement": {"type": "string"},
                    "mood": {"type": "string"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "propose_concept",
            "description": PROPOSE_DESCRIPTION,
            "parameters": {
                "type": "object",
                "properties": {
                    "reference_item_ids": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "1 to 3 item_ids returned by search_portfolio.",
                    },
                    "rationale": {"type": "string"},
                },
                "required": ["reference_item_ids"],
            },
        },
    },
]

SEARCH_TOOL = types.Tool(
    function_declarations=[
        types.FunctionDeclaration(
            name="search_portfolio",
            description="Search this florist's approved portfolio for style examples.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "query": types.Schema(
                        type=types.Type.STRING,
                        description="Natural language description of the desired look.",
                    ),
                    "limit": types.Schema(type=types.Type.INTEGER),
                },
                required=["query"],
            ),
        ),
        types.FunctionDeclaration(
            name="update_vision",
            description="Update the shared vision board from clarified preferences.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "venue": types.Schema(type=types.Type.STRING),
                    "palette": types.Schema(
                        type=types.Type.ARRAY, items=types.Schema(type=types.Type.STRING)
                    ),
                    "flowers": types.Schema(
                        type=types.Type.ARRAY, items=types.Schema(type=types.Type.STRING)
                    ),
                    "arrangement": types.Schema(type=types.Type.STRING),
                    "mood": types.Schema(type=types.Type.STRING),
                },
            ),
        ),
        types.FunctionDeclaration(
            name="propose_concept",
            description=PROPOSE_DESCRIPTION,
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "reference_item_ids": types.Schema(
                        type=types.Type.ARRAY,
                        items=types.Schema(type=types.Type.STRING),
                        description="1 to 3 item_ids returned by search_portfolio.",
                    ),
                    "rationale": types.Schema(type=types.Type.STRING),
                },
                required=["reference_item_ids"],
            ),
        ),
    ]
)


def _chat_models() -> list[str]:
    ordered = [settings.chat_model, *CHAT_FALLBACKS]
    seen: set[str] = set()
    models: list[str] = []
    for model in ordered:
        if model and model not in seen:
            seen.add(model)
            models.append(model)
    return models


def _trace_llm_inputs(inputs: dict) -> dict:
    """Keep traces small: message count and the last message, never the client object."""
    contents = inputs.get("contents") or []
    last = contents[-1] if contents else None
    parts = getattr(last, "parts", None) or []
    texts = [getattr(p, "text", "") for p in parts if getattr(p, "text", None)]
    results = [
        getattr(getattr(p, "function_response", None), "name", "")
        for p in parts
        if getattr(p, "function_response", None)
    ]
    return {
        "models_tried_in_order": _chat_models(),
        "message_count": len(contents),
        "last_role": getattr(last, "role", None),
        "last_text": clip(" ".join(texts)),
        "last_tool_results": results,
    }


def _trace_llm_outputs(response: Any) -> dict:
    """Reply text, requested tool calls, model, and token usage for the LangSmith llm run."""
    candidate = response.candidates[0] if getattr(response, "candidates", None) else None
    parts = (candidate.content.parts if candidate and candidate.content else None) or []
    usage = getattr(response, "usage_metadata", None)
    return {
        "text": clip(" ".join(p.text for p in parts if getattr(p, "text", None))),
        "tool_calls": [
            {"name": p.function_call.name, "args": dict(p.function_call.args or {})}
            for p in parts
            if getattr(p, "function_call", None)
        ],
        "model": getattr(response, "model_version", None),
        "usage_metadata": {
            "input_tokens": getattr(usage, "prompt_token_count", None) or 0,
            "output_tokens": getattr(usage, "candidates_token_count", None) or 0,
            "total_tokens": getattr(usage, "total_token_count", None) or 0,
        },
    }


@traceable(
    run_type="llm",
    name="gemini_chat_call",
    metadata={"ls_provider": "google_genai"},
    process_inputs=_trace_llm_inputs,
    process_outputs=_trace_llm_outputs,
)
async def _generate_with_retries(client: Any, contents: list, config: types.GenerateContentConfig):
    last_error: Exception | None = None
    for model in _chat_models():
        try:
            return await client.models.generate_content(
                model=model, contents=contents, config=config
            )
        except APIError as exc:
            last_error = exc
            logger.warning("Gemini chat model %s returned %s %s", model, exc.code, exc.status)
        except (httpx.RequestError, TimeoutError) as exc:
            last_error = exc
            logger.warning("Gemini chat model %s failed: %s", model, type(exc).__name__)
    if last_error:
        raise last_error
    raise RuntimeError("Chat generation failed")


def _load_florist(florist_id: UUID) -> dict[str, Any]:
    result = (
        get_client()
        .table("florists")
        .select("style_summary,seasonal_rules,pricing_tiers,name")
        .eq("id", str(florist_id))
        .limit(1)
        .execute()
    )
    return result.data[0] if result.data else {}


def _merge_vision(prior: Vision, patch: dict[str, Any]) -> Vision:
    data = prior.model_dump()
    for key in ("venue", "arrangement", "mood"):
        value = patch.get(key)
        if isinstance(value, str) and value.strip():
            data[key] = value.strip()
    for key in ("palette", "flowers"):
        value = patch.get(key)
        if isinstance(value, list) and value:
            data[key] = [str(item).strip() for item in value if str(item).strip()]
    return Vision.model_validate(data)


def _extract_json(text: str) -> dict[str, Any] | None:
    text = (text or "").strip()
    if not text:
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start >= 0 and end > start:
            try:
                return json.loads(text[start : end + 1])
            except json.JSONDecodeError:
                return None
    return None


def _trace_tool_inputs(inputs: dict) -> dict:
    return {"tool": inputs.get("name"), "args": inputs.get("args")}


def _trace_tool_outputs(outputs: Any) -> dict:
    result = outputs[0] if isinstance(outputs, tuple) else outputs
    return result if isinstance(result, dict) else {"result": result}


@traceable(
    run_type="tool",
    name="agent_tool_call",
    process_inputs=_trace_tool_inputs,
    process_outputs=_trace_tool_outputs,
)
def _run_tool(
    name: str,
    args: dict[str, Any],
    florist_id: UUID,
    message: str,
    vision: Vision,
    retrieved_ids: list[UUID],
    session_id: UUID | None = None,
    prior_vision: Vision | None = None,
) -> tuple[Any, Vision]:
    if name == "search_portfolio":
        query = str(args.get("query") or message)
        limit = int(args.get("limit") or 3)
        colors = palette_from_text(message)
        matches = search_portfolio(florist_id, query, limit=limit, colors=colors or None)
        payload = []
        for match in matches:
            retrieved_ids.append(match.item_id)
            payload.append({"item_id": str(match.item_id), "caption": match.caption})
        result: Any = {"matches": payload, "note": "Cite only these item_ids."}
        if not payload:
            result["note"] = (
                "No strong portfolio matches. Explain the gap and ask what to explore next."
            )
        return result, vision
    if name == "update_vision":
        vision = _merge_vision(vision, args)
        return {"ok": True, "vision": vision.model_dump()}, vision
    if name == "propose_concept":
        # A proposal may only use the vision the client had BEFORE this message. Anything the
        # agent fills in during this same turn cannot qualify, so it cannot invent its own brief.
        basis = prior_vision if prior_vision is not None else vision
        return _propose_concept(args, session_id, basis, retrieved_ids), vision
    return {"error": f"Unknown tool {name}"}, vision


def _propose_concept(
    args: dict[str, Any], session_id: UUID | None, vision: Vision, retrieved_ids: list[UUID]
) -> dict[str, Any]:
    """Save a pending proposal. The guardrails live in proposals.check_proposal, not here."""
    if session_id is None:
        return {"ok": False, "reason": "Concept images are not available in this chat."}
    refs: list[UUID] = []
    for raw in args.get("reference_item_ids") or []:
        try:
            refs.append(UUID(str(raw)))
        except ValueError:
            refs.append(UUID(int=0))  # never a real photo, so the seen-photo check rejects it
    try:
        proposal = create_proposal(
            session_id,
            vision,
            refs,
            str(args.get("rationale") or ""),
            extra_seen_ids=set(retrieved_ids),
        )
    except ProposalBlocked as exc:
        note = "Explain this briefly to the client. Do not claim an image exists."
        if "incomplete_vision" in exc.reasons:
            note = (
                "Tell the client their choices are saved and to reply 'go ahead' so the approval "
                "card can be shown. Nothing is generated until they approve it. Do not claim an "
                "image exists, and do not say it will be set up automatically."
            )
        return {
            "ok": False,
            "reason": str(exc),
            "codes": exc.reasons,
            "note": note,
        }
    except Exception as exc:  # noqa: BLE001 - a failed save must not break the chat turn
        logger.warning("propose_concept failed: %s", type(exc).__name__)
        return {"ok": False, "reason": "Could not save the proposal right now."}
    return {
        "ok": True,
        "proposal_id": str(proposal.proposal_id),
        "note": (
            "A confirm card is now shown to the client. No image has been generated. "
            "Tell them an image will only be made if they approve it."
        ),
    }


_UUID = r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
_UUID_LIST = re.compile(
    rf"(?:\b(?:items?|photos?|images?|ids?)\b[\s:#]*)?{_UUID}(?:\s*(?:,|;|and|&)\s*(?:and\s+)?{_UUID})*",
    re.IGNORECASE,
)


def scrub_item_ids(text: str) -> str:
    """Replace raw portfolio item IDs in reply text. IDs belong in cited_item_ids, not prose."""
    cleaned = _UUID_LIST.sub("the examples shown here", text)
    cleaned = re.sub(r"\(\s*the examples shown here\s*\)", "the examples shown here", cleaned)
    return re.sub(r"[ \t]{2,}", " ", cleaned)


def _finalize(
    final_text: str,
    vision: Vision,
    retrieved_ids: list[UUID],
    florist_id: UUID,
) -> GroundedTurn:
    parsed = _extract_json(final_text) or {}
    reply = str(
        parsed.get("reply")
        or final_text
        or (
            "I can help refine your floral vision. Tell me more about colors, flowers, "
            "or the feeling you want."
        )
    ).strip()
    reply = scrub_item_ids(reply)
    if isinstance(parsed.get("vision"), dict):
        vision = _merge_vision(vision, parsed["vision"])

    cited_raw = parsed.get("cited_item_ids") or []
    cited: list[UUID] = []
    allowed = {str(i) for i in retrieved_ids}
    for value in cited_raw:
        text = str(value)
        if text in allowed:
            cited.append(UUID(text))
    if not cited and retrieved_ids:
        cited = list(dict.fromkeys(retrieved_ids))[:3]
    return GroundedTurn(
        reply=reply, vision=vision, sources=matches_for_ids(cited, florist_id)
    )


def _search_fallback(florist_id: UUID, message: str, vision: Vision) -> GroundedTurn:
    colors = palette_from_text(message)
    matches = search_portfolio(florist_id, message, limit=3, colors=colors)
    retrieved_ids = [match.item_id for match in matches]
    if matches:
        bullets = "\n".join(f"- {match.caption}" for match in matches)
        final_text = (
            "Live chat is unavailable for this turn. Here are results from the portfolio:\n"
            f"{bullets}\n\n"
            "Which of these silhouettes or color stories should we keep exploring?"
        )
    elif colors:
        final_text = (
            "Live chat is unavailable for this turn. "
            f"I found no portfolio photos tagged with all of these colors: {', '.join(colors)}. "
            "Would you like to search for one of those colors?"
        )
    else:
        final_text = (
            "Live chat is unavailable for this turn, and the portfolio search found no close "
            "matches. Tell me more about the colors, flowers, or arrangement types to search for."
        )
    if colors:
        vision = _merge_vision(vision, {"palette": colors})
    return _finalize(final_text, vision, retrieved_ids, florist_id)


async def _run_turn_openai(
    florist_id: UUID,
    history: list[Message],
    prior_vision: Vision,
    message: str,
    system: str,
    session_id: UUID | None = None,
) -> GroundedTurn:
    vision = prior_vision.model_copy(deep=True)
    retrieved_ids: list[UUID] = []
    client = get_openai()
    messages: list[dict[str, Any]] = [{"role": "system", "content": system}]
    for entry in history[-12:]:
        messages.append({"role": entry.role, "content": entry.content})
    messages.append({"role": "user", "content": message})

    final_text = ""
    for _ in range(MAX_TOOL_ROUNDS + 1):
        response = client.chat.completions.create(
            model=settings.openai_chat_model,
            messages=messages,
            tools=OPENAI_TOOLS,
            temperature=0.4,
        )
        choice = response.choices[0].message
        tool_calls = choice.tool_calls or []
        if not tool_calls:
            final_text = choice.content or ""
            break
        messages.append(
            {
                "role": "assistant",
                "content": choice.content,
                "tool_calls": [
                    {
                        "id": call.id,
                        "type": "function",
                        "function": {
                            "name": call.function.name,
                            "arguments": call.function.arguments,
                        },
                    }
                    for call in tool_calls
                ],
            }
        )
        for call in tool_calls:
            args = json.loads(call.function.arguments or "{}")
            result, vision = _run_tool(
                call.function.name,
                args,
                florist_id,
                message,
                vision,
                retrieved_ids,
                session_id,
                prior_vision,
            )
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call.id,
                    "content": json.dumps(result),
                }
            )
    return _finalize(final_text, vision, retrieved_ids, florist_id)


async def _run_turn_gemini(
    florist_id: UUID,
    history: list[Message],
    prior_vision: Vision,
    message: str,
    system: str,
    session_id: UUID | None = None,
) -> GroundedTurn:
    vision = prior_vision.model_copy(deep=True)
    retrieved_ids: list[UUID] = []
    contents: list[types.Content] = []
    for entry in history[-12:]:
        contents.append(
            types.Content(
                role="user" if entry.role == "user" else "model",
                parts=[types.Part.from_text(text=entry.content)],
            )
        )
    contents.append(types.Content(role="user", parts=[types.Part.from_text(text=message)]))

    client = get_genai().aio
    config = types.GenerateContentConfig(
        http_options=types.HttpOptions(timeout=GEMINI_REQUEST_TIMEOUT_MS),
        system_instruction=system,
        tools=[SEARCH_TOOL],
        temperature=0.4,
    )
    final_text = ""
    for _ in range(MAX_TOOL_ROUNDS + 1):
        response = await _generate_with_retries(client, contents, config)
        candidate = response.candidates[0] if response.candidates else None
        if not candidate or not candidate.content:
            break
        contents.append(candidate.content)
        function_calls = [
            part.function_call
            for part in (candidate.content.parts or [])
            if getattr(part, "function_call", None)
        ]
        if not function_calls:
            final_text = response.text or ""
            break
        tool_parts: list[types.Part] = []
        for call in function_calls:
            args = dict(call.args or {})
            result, vision = _run_tool(
                call.name or "",
                args,
                florist_id,
                message,
                vision,
                retrieved_ids,
                session_id,
                prior_vision,
            )
            tool_parts.append(
                types.Part.from_function_response(
                    name=call.name or "", response={"result": result}
                )
            )
        contents.append(types.Content(role="user", parts=tool_parts))
    return _finalize(final_text, vision, retrieved_ids, florist_id)


def client_details(intake: Intake | None) -> str:
    """Summarize what the client already told us on the intake form, for the system prompt."""
    if intake is None:
        return "Client details from the intake form: none provided."
    undecided = {"", "not sure yet"}
    lines = ["Client details from the intake form (already answered, do not ask for these again):"]
    lines.append(f"- Venue type: {intake.venue_type}")
    if intake.wedding_date:
        lines.append(f"- Wedding date: {intake.wedding_date.isoformat()}")
    else:
        lines.append("- Wedding date: not given yet (you may ask once, briefly)")
    budget = intake.budget_range.strip()
    if budget.lower() in undecided:
        lines.append("- Budget: client is not sure yet (you may ask once, briefly)")
    else:
        lines.append(f"- Budget: {budget}")
    needed = {name: count for name, count in intake.needed_items.items() if count}
    if needed:
        lines.append("- Items needed: " + ", ".join(f"{count} x {name}" for name, count in needed.items()))
    return "\n".join(lines)


def _trace_turn_inputs(inputs: dict) -> dict:
    """The client's message and counts only. Intake details (name, email) stay out of traces."""
    return {
        "message": clip(inputs.get("message")),
        "history_messages": len(inputs.get("history") or []),
        "session_id": str(inputs.get("session_id") or ""),
    }


def _trace_turn_outputs(turn: Any) -> dict:
    vision = getattr(turn, "vision", None)
    return {
        "reply": clip(getattr(turn, "reply", "")),
        "cited_photos": len(getattr(turn, "sources", []) or []),
        "vision": vision.model_dump() if vision is not None else {},
    }


@traceable(
    run_type="chain",
    name="agent_turn",
    process_inputs=_trace_turn_inputs,
    process_outputs=_trace_turn_outputs,
)
async def run_turn(
    florist_id: UUID,
    history: list[Message],
    prior_vision: Vision,
    message: str,
    intake: Intake | None = None,
    session_id: UUID | None = None,
) -> GroundedTurn:
    tag_run(session_id=session_id, provider="openai" if openai_enabled() else "gemini")
    florist = _load_florist(florist_id)
    system = (
        f"{SYSTEM_PROMPT}\n\n{client_details(intake)}\n\nFlorist: {florist.get('name') or 'Studio'}\n"
        f"Style summary: {florist.get('style_summary') or 'Not configured'}\n"
        f"Seasonal rules JSON: {json.dumps(florist.get('seasonal_rules') or {})}\n"
        f"Pricing guidance JSON: {json.dumps(florist.get('pricing_tiers') or {})}\n"
        f"Current vision JSON: {prior_vision.model_dump_json()}\n"
        "Always respond with a JSON object containing reply, vision, and cited_item_ids.\n"
    )
    if openai_enabled():
        try:
            return await _run_turn_openai(
                florist_id, history, prior_vision, message, system, session_id
            )
        except Exception as exc:  # noqa: BLE001 — provider outages fall through
            logger.warning("OpenAI chat failed: %s", type(exc).__name__)
    if settings.gemini_api_key:
        try:
            async with asyncio.timeout(GEMINI_TURN_TIMEOUT_SECONDS):
                return await _run_turn_gemini(
                    florist_id, history, prior_vision, message, system, session_id
                )
        except (APIError, httpx.RequestError, RuntimeError, TimeoutError) as exc:
            logger.warning("Gemini conversation fell back to portfolio search: %s", type(exc).__name__)
    return _search_fallback(florist_id, message, prior_vision)
