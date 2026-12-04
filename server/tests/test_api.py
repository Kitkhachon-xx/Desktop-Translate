import base64
import io
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from dt_contract.models import OcrLine
from dt_server.api import make_app
from dt_server.gemini import QuotaExceeded

GLOSSARIES = Path(__file__).resolve().parents[2] / "shared" / "glossaries"
AUTH = {"Authorization": "Bearer secret"}
LINE = {"box": {"x": 1, "y": 2, "w": 30, "h": 10}, "text": "HELLO", "confidence": 1.0}


def png_b64() -> str:
    buf = io.BytesIO()
    Image.new("RGB", (40, 20), "white").save(buf, "PNG")
    return base64.b64encode(buf.getvalue()).decode()


class Fake:
    def __init__(self, result=((LINE, "สวัสดี"),)):
        self.result = result
        self.calls = []

    def __call__(self, image, context, glossary):
        self.calls.append((image, context, glossary))
        if isinstance(self.result, Exception):
            raise self.result
        return [(OcrLine.model_validate(line), th) for line, th in self.result]


@pytest.fixture
def fake():
    return Fake()


@pytest.fixture
def client(fake):
    return TestClient(make_app(fake, "secret", GLOSSARIES), raise_server_exceptions=False)


def test_health_open(client):
    r = client.get("/health")
    assert r.status_code == 200 and r.json() == {"ok": True}


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer wrong"}, {"Authorization": "secret"}])
def test_no_token_401_and_no_engine_call(client, fake, headers):
    r = client.post("/screen", json={"image_b64": "x"}, headers=headers)
    assert r.status_code == 401 and r.headers["WWW-Authenticate"] == "Bearer"
    assert fake.calls == []


def test_bad_base64_422(client, fake):
    r = client.post("/screen", json={"image_b64": "not base64!!"}, headers=AUTH)
    assert r.status_code == 422 and fake.calls == []


def test_oversize_413(client, fake):
    big = base64.b64encode(b"\0" * (11 * 1024 * 1024)).decode()
    r = client.post("/screen", json={"image_b64": big}, headers=AUTH)
    assert r.status_code == 413 and fake.calls == []


def test_not_image_422(client, fake):
    junk = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"corrupt" * 10).decode()
    r = client.post("/screen", json={"image_b64": junk}, headers=AUTH)
    assert r.status_code == 422 and "not an image" in r.json()["detail"]
    assert fake.calls == []


@pytest.mark.parametrize("gid", ["nope", "../pgr", "UPPER"])
def test_unknown_glossary_404(client, fake, gid):
    r = client.post("/screen", json={"image_b64": png_b64(), "glossary_id": gid}, headers=AUTH)
    assert r.status_code == 404 and r.json()["detail"] == f"glossary not found: {gid}"
    assert fake.calls == []


def test_screen_happy_path(client, fake):
    body = {"image_b64": png_b64(), "context": ["prev"], "glossary_id": "pgr"}
    r = client.post("/screen", json=body, headers=AUTH)
    assert r.status_code == 200
    assert r.json()["lines"] == [LINE] and r.json()["translations"] == ["สวัสดี"]
    image, context, glossary = fake.calls[0]
    assert image == base64.b64decode(body["image_b64"]) and context == ["prev"] and glossary.id == "pgr"


def test_screen_no_text(client, fake):
    fake.result = ()
    r = client.post("/screen", json={"image_b64": png_b64()}, headers=AUTH)
    assert r.status_code == 200 and r.json()["lines"] == [] and r.json()["translations"] == []


def test_quota_429(client, fake):
    fake.result = QuotaExceeded()
    r = client.post("/screen", json={"image_b64": png_b64()}, headers=AUTH)
    assert r.status_code == 429


def test_backend_error_502_without_details(client, fake):
    fake.result = RuntimeError("Gemini HTTP 500 secret-ish body")
    r = client.post("/screen", json={"image_b64": png_b64()}, headers=AUTH)
    assert r.status_code == 502 and "Gemini" not in r.text


def test_empty_token_refused(fake):
    with pytest.raises(ValueError):
        make_app(fake, "", GLOSSARIES)


@pytest.mark.parametrize("path", ["/openapi.json", "/docs", "/redoc", "/ocr"])
def test_removed_and_docs_routes_404(client, path):
    assert client.get(path).status_code == 404


def plan_b_client(fake, translate=None, warm=None):
    return TestClient(make_app(fake, "secret", GLOSSARIES, translate=translate, warm=warm), raise_server_exceptions=False)


def test_translate_route_calls_backup_model(fake):
    seen = []
    c = plan_b_client(fake, translate=lambda lines, ctx, g: seen.append((lines, ctx, g.id)) or [f"TH {l}" for l in lines])
    r = c.post("/translate", json={"lines": ["Hi", "Bye"], "context": ["prev"], "glossary_id": "pgr"}, headers=AUTH)
    assert r.status_code == 200 and r.json()["translations"] == ["TH Hi", "TH Bye"]
    assert seen == [(["Hi", "Bye"], ["prev"], "pgr")]


def test_translate_needs_token_and_valid_input(fake):
    c = plan_b_client(fake, translate=lambda *a: ["x"])
    assert c.post("/translate", json={"lines": ["Hi"]}).status_code == 401
    assert c.post("/translate", json={"lines": []}, headers=AUTH).status_code == 422
    assert c.post("/translate", json={"lines": ["Hi"], "glossary_id": "nope"}, headers=AUTH).status_code == 404


def test_translate_wrong_count_or_error_is_502(fake):
    assert plan_b_client(fake, translate=lambda *a: []).post("/translate", json={"lines": ["Hi"]}, headers=AUTH).status_code == 502

    def boom(*a):
        raise RuntimeError("gpu")

    assert plan_b_client(fake, translate=boom).post("/translate", json={"lines": ["Hi"]}, headers=AUTH).status_code == 502


def test_warm_needs_token_and_starts_backup(fake):
    started = []
    c = plan_b_client(fake, warm=lambda: started.append(1))
    assert c.post("/warm").status_code == 401 and started == []
    assert c.post("/warm", headers=AUTH).json() == {"ok": True} and started == [1]


def test_plan_b_not_configured_is_503(fake):
    c = plan_b_client(fake)
    assert c.post("/translate", json={"lines": ["Hi"]}, headers=AUTH).status_code == 503
    assert c.post("/warm", headers=AUTH).status_code == 503
