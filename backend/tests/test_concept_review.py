import base64
from io import BytesIO
from types import SimpleNamespace
from uuid import uuid4

from fastapi.testclient import TestClient
from google.genai.errors import ClientError
from PIL import Image

from app.config import settings
from app.main import app
from app.services import briefs, concept_reviews, mockups, sessions


class MemoryTable:
    def __init__(self, rows):
        self.rows = rows
        self.filters = {}
        self.values = None
        self.new_row = None
        self.not_null = set()

    def select(self, _fields, **_kwargs):
        return self

    def eq(self, field, value):
        self.filters[field] = value
        return self

    def order(self, *_args, **_kwargs):
        return self

    @property
    def not_(self):
        return self

    def is_(self, field, value):
        assert value == "null"
        self.not_null.add(field)
        return self

    def limit(self, _count):
        return self

    def update(self, values):
        self.values = values
        return self

    def upsert(self, new_row, **_kwargs):
        self.new_row = new_row
        return self

    def execute(self):
        if self.new_row:
            row = {"review_status": "pending_review", "review_note": "", **self.new_row}
            self.rows.insert(0, row)
            return SimpleNamespace(data=[row])
        rows = [
            row for row in self.rows
            if all(row.get(field) == value for field, value in self.filters.items())
            and all(row.get(field) is not None for field in self.not_null)
        ]
        if self.values:
            for row in rows:
                row.update(self.values)
        return SimpleNamespace(data=rows, count=len(rows))


def test_pending_reviews_require_a_florist_key_and_use_florist_scope(monkeypatch):
    monkeypatch.setattr(settings, "app_mode", "live")
    monkeypatch.setattr(settings, "florist_review_key", "florist-test-key")
    session_id = str(uuid4())

    def pending_reviews(name, params):
        assert name == "pending_mockup_reviews"
        assert params == {"p_florist_id": str(settings.florist_id)}
        return [{
            "session_id": session_id,
            "client_name": "Wedding client",
            "venue": "Garden terrace",
            "submitted_at": "2026-12-05T21:00:00Z",
        }]

    monkeypatch.setattr(concept_reviews, "rpc", pending_reviews)
    client = TestClient(app)
    path = "/api/florist/mockups"
    assert client.get(path).status_code == 401
    assert client.get(path, headers={"Authorization": "Bearer wrong-key"}).status_code == 401
    queue = client.get(path, headers={"Authorization": "Bearer florist-test-key"})
    assert queue.status_code == 200
    assert queue.headers["cache-control"] == "no-store"
    assert queue.json() == pending_reviews(
        "pending_mockup_reviews", {"p_florist_id": str(settings.florist_id)},
    )


def test_venue_mockup_release_requires_current_florist_approval(monkeypatch):
    session_id = str(uuid4())
    ref_id = uuid4()
    payload = BytesIO()
    Image.new("RGB", (20, 10), "green").save(payload, format="PNG")
    png = payload.getvalue()
    rows = {
        "vision_sessions": [{
            "id": session_id, "florist_id": str(settings.florist_id), "venue_type": "Garden terrace",
        }],
        "vision_briefs": [{"session_id": session_id, "share_token": "test-share"}],
        "session_messages": [],
        "florists": [{"id": str(settings.florist_id)}],
        "concepts": [],
        "concept_proposals": [],
        "guardrail_events": [],
    }
    db = SimpleNamespace(table=lambda name: MemoryTable(rows[name]))
    for service in (briefs, concept_reviews, mockups, sessions):
        monkeypatch.setattr(service, "get_client", lambda: db)
    monkeypatch.setattr(settings, "app_mode", "live")
    monkeypatch.setattr(settings, "florist_review_key", "florist-test-key")
    monkeypatch.setattr(mockups, "seen_item_ids", lambda *_: {ref_id})
    monkeypatch.setattr(mockups, "get_portfolio_rows", lambda *_: [
        {"id": str(ref_id), "object_path": "reference.png"},
    ])
    monkeypatch.setattr(concept_reviews, "matches_for_ids", lambda *_: [])
    monkeypatch.setattr(mockups, "download_bytes", lambda *_: png)

    def render(prompt, images):
        assert "actual venue" in prompt
        assert [mime for _, mime in images] == ["image/jpeg", "image/png"]
        return png, "test-image-model"

    stored = {}
    monkeypatch.setattr(mockups, "upload_bytes", lambda _, path, data, _mime: stored.update({path: data}))
    monkeypatch.setattr(concept_reviews, "download_bytes", lambda _, path: stored[path])
    monkeypatch.setattr(concept_reviews, "signed_url", lambda _, path, **_kw: f"https://private/{path}")

    client = TestClient(app)
    session_path = f"/api/sessions/{session_id}"
    review_path = f"/api/florist/sessions/{session_id}"
    brief_path = "/api/briefs/test-share"
    headers = {"Authorization": "Bearer florist-test-key"}
    request = {
        "vision": {"venue": "Garden terrace", "flowers": ["rose"]},
        "reference_ids": [str(ref_id)],
        "request_id": str(uuid4()),
        "venue_photo_base64": base64.b64encode(png).decode(),
    }
    invalid = client.post(f"{session_path}/mockups", json={**request, "venue_photo_base64": "!!!"})
    assert invalid.status_code == 400

    def zero_image_quota(*_args):
        raise ClientError(429, {"error": {
            "message": "Quota exceeded for generate_content_free_tier_requests, limit: 0",
        }})

    with monkeypatch.context() as provider:
        provider.setattr(settings, "gemini_api_key", "test-key")
        provider.setattr(mockups, "openai_enabled", lambda: False)
        provider.setattr(mockups, "_generate_with_gemini", zero_image_quota)
        failed = client.post(f"{session_path}/mockups", json=request)
        assert failed.status_code == 503
        assert "no free-tier image generation quota" in failed.json()["detail"]
        assert rows["concepts"] == []
        assert stored == {}

    monkeypatch.setattr(mockups, "_generate_with_refs", render)
    generated = client.post(f"{session_path}/mockups", json=request)
    assert generated.status_code == 200
    draft = generated.json()
    assert draft["status"] == "pending_review"
    assert draft["display_url"] is None
    assert client.get(f"{session_path}/mockup").json() == draft
    concept_id = draft["concept_id"]
    image_path = f"{session_path}/mockups/{concept_id}/image"
    decision_path = f"{review_path}/mockups/{concept_id}/decision"
    assert client.get(image_path).status_code == 409
    assert client.get(f"{brief_path}/mockups/{concept_id}/image").status_code == 409
    assert client.get(brief_path).json()["concepts"] == []
    assert client.get(f"{review_path}/mockup").status_code == 401
    assert client.post(decision_path, json={"decision": "approved"}).status_code == 401
    review = client.get(f"{review_path}/mockup", headers=headers).json()
    assert review["venue_photo_url"].endswith(".jpg")
    assert review["draft_url"].endswith(".png")
    assert client.post(f"{session_path}/mockups", json=request).json() == draft

    approved = client.post(decision_path, headers=headers, json={"decision": "approved"})
    assert approved.json()["display_url"] == image_path
    assert client.get(f"{session_path}/mockup").json() == approved.json()
    released = client.get(image_path)
    assert released.content == png
    assert released.headers["cache-control"] == "no-store"
    brief_concept, = client.get(brief_path).json()["concepts"]
    assert client.get(brief_concept["display_url"]).content == png

    regenerated = client.post(
        f"{session_path}/mockups", json={**request, "request_id": str(uuid4())},
    ).json()
    assert regenerated["status"] == "pending_review"
    assert client.get(image_path).status_code == 404
    assert client.get(brief_path).json()["concepts"] == []
    assert client.post(decision_path, headers=headers, json={"decision": "approved"}).status_code == 409
    latest_id = regenerated["concept_id"]
    rejected = client.post(
        f"{review_path}/mockups/{latest_id}/decision", headers=headers,
        json={"decision": "changes_requested", "note": "Make the flowers smaller."},
    )
    assert rejected.json()["review_note"] == "Make the flowers smaller."
    assert client.get(f"{session_path}/mockups/{latest_id}/image").status_code == 409

    # The next submission uses the saved vision, pricing benchmark, and exact client selection.
    rows["vision_sessions"][0].update({
        "vision": {"needed_items": {"medium centerpieces": 6}},
        "client_name": "Wedding client",
    })
    board_path = f"{session_path}/vision-board"
    board_update = {
        "venue": "Garden terrace",
        "mood": "Airy",
        "arrangement": "medium centerpieces",
        "palette": ["pink"],
        "flowers": ["garden rose"],
        "wedding_date": "2027-06-18",
        "budget_range": "$2,000–$3,000",
    }
    saved = client.put(board_path, json=board_update)
    assert saved.status_code == 200
    assert saved.json()["vision"] == {
        **{key: board_update[key] for key in ("venue", "mood", "arrangement", "palette", "flowers")},
        "needed_items": {"medium centerpieces": 6},
    }
    assert saved.json()["intake"]["wedding_date"] == "2027-06-18"
    assert saved.json()["intake"]["budget_range"] == board_update["budget_range"]
    assert saved.json()["intake"]["client_name"] == "Wedding client"
    transcript = [
        {"role": "user", "content": "Please keep the arrangements below guests' eye level."},
        {"role": "assistant", "content": "I can show you some low centerpieces."},
    ]
    rows["session_messages"].extend({**entry, "session_id": session_id} for entry in transcript)
    context = {
        "pinterest_url": "https://www.pinterest.com/client/garden-wedding/",
        "additional_details": "The venue has a strict two-hour setup window.",
    }

    def render_board(prompt, images):
        assert "Garden terrace" in prompt
        assert '"medium centerpieces": 6' in prompt
        assert context["additional_details"] not in prompt
        assert transcript[0]["content"] not in prompt
        assert images == [(png, "image/png")]
        return png, "test-image-model"

    monkeypatch.setattr(mockups, "_generate_with_refs", render_board)
    submission_path = f"{session_path}/vision-submissions"
    submission_request = {
        "request_id": str(uuid4()), "reference_ids": [str(ref_id)], "context": context,
    }
    unsafe_link = {**context, "pinterest_url": "https://pinterest.com.evil.example/board"}
    assert client.post(
        submission_path, json={**submission_request, "context": unsafe_link},
    ).status_code == 422
    submitted = client.post(submission_path, json=submission_request)
    assert submitted.status_code == 201
    assert submitted.json()["price_range"] is None
    assert submitted.json()["submitted_board"] is None
    assert submitted.json()["display_url"] is None
    rows["session_messages"].append({
        "session_id": session_id, "role": "user", "content": "Message sent after submission.",
    })
    assert client.post(submission_path, json=submission_request).json() == submitted.json()
    assert client.post(
        submission_path, json={**submission_request, "request_id": str(uuid4())},
    ).status_code == 409
    assert client.put(
        board_path, json={**board_update, "wedding_date": None, "venue": "Ballroom", "budget_range": ""},
    ).json()["intake"]["wedding_date"] is None

    review = client.get(f"{review_path}/mockup", headers=headers).json()
    assert review["draft_estimate"]["range"] == {"low": 1650, "high": 1650}
    assert review["submitted_board"]["needed_items"] == {"medium centerpieces": 6}
    assert review["submitted_board"]["context"] == context
    assert review["submitted_board"]["chat_history"] == transcript
    assert review["concept"]["vision"]["venue"] == "Garden terrace"
    assert review["submitted_board"]["budget_range"] == board_update["budget_range"]
    new_id = submitted.json()["concept_id"]
    decision = client.post(
        f"{review_path}/mockups/{new_id}/decision", headers=headers,
        json={"decision": "approved", "price_range": {"low": 1800, "high": 2000}},
    )
    assert decision.status_code == 200
    released = client.get(f"{session_path}/mockup").json()
    assert released["price_range"] == {"low": 1800, "high": 2000}
    assert released["submitted_board"]["wedding_date"] == "2027-06-18"
    assert "context" not in released["submitted_board"]
    assert "chat_history" not in released["submitted_board"]
    released_brief_concept, = client.get(brief_path).json()["concepts"]
    assert released_brief_concept["submitted_board"] == released["submitted_board"]
    assert client.get(released["display_url"]).content == png
