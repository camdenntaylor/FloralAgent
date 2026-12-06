from fastapi.testclient import TestClient

from app.main import app
from app.services.image_gen import ImageGenError

client = TestClient(app)


def test_generate_image_requires_an_api_key(monkeypatch):
    def missing_key(_prompt: str):
        raise ImageGenError("Add your Gemini API key to GEMINI_API_KEY in .env, then restart the API.")

    monkeypatch.setattr("app.main.generate_arrangement_image", missing_key)
    response = client.post("/api/generate-image", json={"prompt": "pink garden roses"})
    assert response.status_code == 400
    assert "GEMINI_API_KEY" in response.json()["detail"]


def test_generate_image_returns_the_picture(monkeypatch):
    monkeypatch.setattr(
        "app.main.generate_arrangement_image",
        lambda _prompt: (b"\x89PNG\r\n", "image/png"),
    )
    response = client.post("/api/generate-image", json={"prompt": "  loose peach bouquet  "})
    assert response.status_code == 200
    body = response.json()
    assert body["mime_type"] == "image/png"
    assert body["data_url"].startswith("data:image/png;base64,")


def test_generate_image_rejects_a_blank_prompt():
    assert client.post("/api/generate-image", json={"prompt": "   "}).status_code == 422
