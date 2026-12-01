import base64
import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from dt_contract.models import Health, OcrResponse, ScreenResponse, TranslateResponse
from mock.mock_server import app

client = TestClient(app)
AUTH = {"Authorization": "Bearer dev-token"}


def png_b64(w=40, h=20):
    buf = io.BytesIO()
    Image.new("RGB", (w, h), "white").save(buf, "PNG")
    return base64.b64encode(buf.getvalue()).decode()


def test_health_no_auth():
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"ok": True}


def test_translate_requires_token():
    assert client.post("/translate", json={"lines": ["Hi"]}).status_code == 401
    bad = {"Authorization": "Bearer nope"}
    assert client.post("/translate", json={"lines": ["Hi"]}, headers=bad).status_code == 401


def test_token_from_env(monkeypatch):
    monkeypatch.setenv("DT_API_TOKEN", "s3cret")
    body = {"lines": ["Hi"]}
    assert client.post("/translate", json=body, headers=AUTH).status_code == 401
    ok = client.post("/translate", json=body, headers={"Authorization": "Bearer s3cret"})
    assert ok.status_code == 200


def test_translate_echo():
    r = client.post("/translate", json={"lines": ["Hi"]}, headers=AUTH)
    assert r.status_code == 200
    assert r.json()["translations"] == ["[TH] Hi"]
    assert r.json()["cached"] == [False]


def test_responses_validate():
    Health.model_validate(client.get("/health").json())
    TranslateResponse.model_validate(
        client.post("/translate", json={"lines": ["Hi"]}, headers=AUTH).json()
    )
    ocr = OcrResponse.model_validate(
        client.post("/ocr", json={"image_b64": png_b64()}, headers=AUTH).json()
    )
    assert [l.text for l in ocr.lines] == ["HELLO"]
    assert ocr.lines[0].box.model_dump() == {"x": 0, "y": 0, "w": 40, "h": 20}
    screen = ScreenResponse.model_validate(
        client.post("/screen", json={"image_b64": png_b64()}, headers=AUTH).json()
    )
    assert screen.translations == ["[TH] HELLO"]
    assert [l.text for l in screen.lines] == ["HELLO"]


@pytest.mark.parametrize("path", ["/ocr", "/screen"])
def test_bad_image_422(path):
    r = client.post(path, json={"image_b64": "not-an-image"}, headers=AUTH)
    assert r.status_code == 422


@pytest.mark.parametrize("path", ["/translate", "/screen"])
def test_unknown_glossary_404(path):
    body = {"lines": ["Hi"]} if path == "/translate" else {"image_b64": png_b64()}
    r = client.post(path, json={**body, "glossary_id": "nope"}, headers=AUTH)
    assert r.status_code == 404
    assert client.post(path, json={**body, "glossary_id": "pgr"}, headers=AUTH).status_code == 200


def test_401_has_bearer_challenge():
    r = client.post("/translate", json={"lines": ["Hi"]})
    assert r.headers["www-authenticate"] == "Bearer"
