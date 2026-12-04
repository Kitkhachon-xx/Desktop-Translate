import base64
import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from dt_contract.models import Health, ScreenResponse
from mock.mock_server import app

client = TestClient(app)
AUTH = {"Authorization": "Bearer dev-token"}


def png_b64(w=40, h=20):
    buf = io.BytesIO()
    Image.new("RGB", (w, h), "white").save(buf, "PNG")
    return base64.b64encode(buf.getvalue()).decode()


def test_health_no_auth():
    r = client.get("/health")
    assert r.status_code == 200 and r.json() == {"ok": True}


def test_screen_requires_token_with_bearer_challenge():
    r = client.post("/screen", json={"image_b64": png_b64()})
    assert r.status_code == 401 and r.headers["www-authenticate"] == "Bearer"
    bad = {"Authorization": "Bearer nope"}
    assert client.post("/screen", json={"image_b64": png_b64()}, headers=bad).status_code == 401


def test_token_from_env(monkeypatch):
    monkeypatch.setenv("DT_API_TOKEN", "s3cret")
    body = {"image_b64": png_b64()}
    assert client.post("/screen", json=body, headers=AUTH).status_code == 401
    assert client.post("/screen", json=body, headers={"Authorization": "Bearer s3cret"}).status_code == 200


def test_screen_canned_response():
    Health.model_validate(client.get("/health").json())
    screen = ScreenResponse.model_validate(client.post("/screen", json={"image_b64": png_b64()}, headers=AUTH).json())
    assert screen.translations == ["[TH] HELLO"] and [l.text for l in screen.lines] == ["HELLO"]
    assert screen.lines[0].box.model_dump() == {"x": 0, "y": 0, "w": 40, "h": 20}


def test_bad_image_422():
    assert client.post("/screen", json={"image_b64": "not-an-image"}, headers=AUTH).status_code == 422


def test_unknown_glossary_404():
    body = {"image_b64": png_b64()}
    assert client.post("/screen", json={**body, "glossary_id": "nope"}, headers=AUTH).status_code == 404
    assert client.post("/screen", json={**body, "glossary_id": "pgr"}, headers=AUTH).status_code == 200


def test_translate_echo_and_warm():
    r = client.post("/translate", json={"lines": ["Hi", "Bye"]}, headers=AUTH)
    assert r.status_code == 200 and r.json()["translations"] == ["[TH] Hi", "[TH] Bye"]
    assert client.post("/translate", json={"lines": ["Hi"]}).status_code == 401
    assert client.post("/warm", headers=AUTH).json() == {"ok": True}


def test_quota_mode_makes_screen_429(monkeypatch):
    monkeypatch.setenv("DT_MOCK_QUOTA", "1")  # lets clients exercise their Plan B fallback
    assert client.post("/screen", json={"image_b64": png_b64()}, headers=AUTH).status_code == 429
    assert client.post("/translate", json={"lines": ["Hi"]}, headers=AUTH).status_code == 200
