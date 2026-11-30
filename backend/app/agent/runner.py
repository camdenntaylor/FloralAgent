"""Deterministic demo adapter. See docs/BUILD_CHECKLIST.md for live mode."""

from app.models import Session


def reply(session: Session) -> str:
    turns = sum(message.role == "user" for message in session.messages)
    questions = [
        "What colors would you like to see, and do you prefer a loose garden feel or a structured look?",
        "Which flowers do you love, and which arrangements matter most to you?",
        "What should the florist know about your venue, priorities, or flowers you want to avoid?",
    ]
    return (
        "Demo response — your preferences are saved for this local session. "
        + questions[(turns - 1) % len(questions)]
        + " Real portfolio retrieval and image generation are team integration tasks."
    )
