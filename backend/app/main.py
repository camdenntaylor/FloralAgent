"""Local-only development API. State is intentionally in memory, lost on reload.

Live integration belongs in these existing handlers. See docs/BUILD_CHECKLIST.md.
"""

from uuid import UUID, uuid4

from fastapi import FastAPI, HTTPException

from app.agent.runner import reply
from app.config import Settings
from app.models import ChatRequest, Intake, Message, Session

settings = Settings()
app = FastAPI(title="Floral Agent", version="0.1.0")
sessions: dict[UUID, Session] = {}


@app.get("/api/health")
def health():
    return {"status": "ok", "mode": settings.app_mode}


@app.post("/api/sessions", response_model=Session, status_code=201)
def create_session(intake: Intake):
    session = Session(id=uuid4(), intake=intake)
    sessions[session.id] = session
    return session


@app.get("/api/sessions/{session_id}", response_model=Session)
def get_session(session_id: UUID):
    if session_id not in sessions:
        raise HTTPException(404, "Session not found")
    return sessions[session_id]


@app.post("/api/sessions/{session_id}/chat", response_model=Session)
def chat(session_id: UUID, request: ChatRequest):
    session = get_session(session_id)
    session.messages.append(Message(role="user", content=request.message))
    session.messages.append(Message(role="assistant", content=reply(session)))
    return session
