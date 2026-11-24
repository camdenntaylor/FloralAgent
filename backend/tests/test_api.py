import pytest
from fastapi.testclient import TestClient

from app.main import app, sessions

client = TestClient(app)


@pytest.fixture(autouse=True)
def reset_sessions():
    sessions.clear()
    yield
    sessions.clear()


def test_intake_and_chat_keep_sessions_separate():
    first = client.post("/api/sessions", json={"venue_type": "garden"})
    second = client.post("/api/sessions", json={"venue_type": "ballroom"})
    assert first.status_code == 201
    result = client.post(
        f"/api/sessions/{first.json()['id']}/chat", json={"message": "Blush and ivory"}
    )
    assert result.status_code == 200
    assert result.json()["messages"][-2]["content"] == "Blush and ivory"
    untouched = client.get(f"/api/sessions/{second.json()['id']}")
    assert untouched.status_code == 200
    assert untouched.json()["messages"] == []
    assert "Demo response" in result.json()["messages"][-1]["content"]


def test_invalid_intake_and_unknown_session():
    assert client.post("/api/sessions", json={"venue_type": ""}).status_code == 422
    assert client.post("/api/sessions", json={"venue_type": "garden", "wedding_date": "bad"}).status_code == 422
    assert client.post(
        "/api/sessions/00000000-0000-0000-0000-000000000000/chat", json={"message": "hi"}
    ).status_code == 404


@pytest.mark.parametrize("message", ["", "   ", "x" * 4001])
def test_rejects_invalid_messages(message):
    session = client.post("/api/sessions", json={"venue_type": "garden"}).json()
    assert client.post(
        f"/api/sessions/{session['id']}/chat", json={"message": message}
    ).status_code == 422
