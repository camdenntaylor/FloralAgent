"""B. Implement a complete live turn here and call it from main.py in live mode."""
from uuid import UUID

from app.contracts import GroundedTurn, Vision
from app.models import Message


async def run_turn(
    florist_id: UUID, history: list[Message], prior_vision: Vision, message: str,
) -> GroundedTurn:
    """Load approved florist style and rules. Interpret new preferences in the
    context of history, preserving earlier choices unless the client revises them.
    Let the chat model request search_portfolio for style/examples. Inject florist_id
    from server context. Supply retrieved IDs and captions as evidence alongside
    system_prompt.py, then ask the model for reply, updated vision and cited IDs.
    Resolve IDs against actual tool results before returning sources. If evidence
    is missing, explain the gap or ask a clarifying question. Bound tool iterations.
    The API caller persists this turn and its source IDs in the owned session.
    """
    raise NotImplementedError("Implement retrieval-grounded chat")
