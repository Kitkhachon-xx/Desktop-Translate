import base64
import io
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from dt_server.api import make_app

GLOSSARIES = Path(__file__).resolve().parents[2] / "shared" / "glossaries"
AUTH = {"Authorization": "Bearer secret"}
LINE = {"box": {"x": 1, "y": 2, "w": 30, "h": 10}, "text": "HELLO", "confidence": 0.9}


def png_b64() -> str:
    buf = io.BytesIO()
    Image.new("RGB", (40, 20), "white").save(buf, "PNG")
    return base64.b64encode(buf.getvalue()).decode()


class Fakes:
    def __init__(self, lines=(LINE,)):
        self.lines = list(lines)
        self.calls = []

    def ocr(self, image_bytes: bytes) -> list[dict]:
        self.calls.append(("ocr", image_bytes))
        return self.lines

    def translate(self, req: dict) -> dict:
        self.calls.append(("translate", req))
        n = len(req["lines"])
        return {"translations": [f"TH {t}" for t in req["lines"]], "cached": [False] * n, "elapsed_ms": 999999}


@pytest.fixture
def fakes():
    return Fakes()


@pytest.fixture
def client(fakes):
    return TestClient(make_app(fakes.ocr, fakes.translate, "secret", GLOSSARIES))


def test_health_open(client):
    r = client.get("/health")
    assert r.status_code == 200 and r.json() == {"ok": True}


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer wrong"}, {"Authorization": "secret"}])
@pytest.mark.parametrize("path,body", [("/ocr", {"image_b64": "x"}), ("/translate", {"lines": ["hi"]}), ("/screen", {"image_b64": "x"})])
def test_no_token_401_and_no_engine_call(client, fakes, headers, path, body):
    r = client.post(path, json=body, headers=headers)
    assert r.status_code == 401
    assert r.headers["WWW-Authenticate"] == "Bearer"
    assert fakes.calls == []


@pytest.mark.parametrize("path", ["/ocr", "/screen"])
def test_bad_base64_422(client, fakes, path):
    r = client.post(path, json={"image_b64": "not base64!!"}, headers=AUTH)
    assert r.status_code == 422 and fakes.calls == []


def test_oversize_413(client, fakes):
    big = base64.b64encode(b"\0" * (11 * 1024 * 1024)).decode()
    r = client.post("/ocr", json={"image_b64": big}, headers=AUTH)
    assert r.status_code == 413 and fakes.calls == []


@pytest.mark.parametrize("path", ["/ocr", "/screen"])
def test_not_image_422(client, fakes, path):
    junk = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"corrupt" * 10).decode()
    r = client.post(path, json={"image_b64": junk}, headers=AUTH)
    assert r.status_code == 422 and "not an image" in r.json()["detail"]
    assert fakes.calls == []


@pytest.mark.parametrize("gid", ["nope", "../pgr", "UPPER"])
@pytest.mark.parametrize("path,body", [("/translate", {"lines": ["hi"]}), ("/screen", {"image_b64": png_b64()})])
def test_unknown_glossary_404(client, fakes, gid, path, body):
    r = client.post(path, json={**body, "glossary_id": gid}, headers=AUTH)
    assert r.status_code == 404 and r.json()["detail"] == f"glossary not found: {gid}"
    assert fakes.calls == []


def test_request_model_422_before_engine(client, fakes):
    r = client.post("/translate", json={"lines": []}, headers=AUTH)
    assert r.status_code == 422 and fakes.calls == []


def test_screen_empty_skips_translate(fakes):
    fakes.lines = []
    client = TestClient(make_app(fakes.ocr, fakes.translate, "secret", GLOSSARIES))
    r = client.post("/screen", json={"image_b64": png_b64()}, headers=AUTH)
    assert r.status_code == 200
    assert r.json()["lines"] == [] and r.json()["translations"] == []
    assert [c[0] for c in fakes.calls] == ["ocr"]


def test_screen_happy_path(client, fakes):
    body = {"image_b64": png_b64(), "context": ["prev"], "glossary_id": "pgr"}
    r = client.post("/screen", json=body, headers=AUTH)
    assert r.status_code == 200
    out = r.json()
    assert out["lines"] == [LINE] and out["translations"] == ["TH HELLO"]
    assert out["elapsed_ms"] < 999999  # gateway wall time, not the GPU's
    assert fakes.calls[0] == ("ocr", base64.b64decode(body["image_b64"]))
    assert fakes.calls[1] == ("translate", {"lines": ["HELLO"], "context": ["prev"], "glossary_id": "pgr"})


def test_screen_chunks_over_50_lines(fakes):
    fakes.lines = [{**LINE, "text": f"L{i}"} for i in range(120)]
    client = TestClient(make_app(fakes.ocr, fakes.translate, "secret", GLOSSARIES))
    r = client.post("/screen", json={"image_b64": png_b64()}, headers=AUTH)
    assert r.status_code == 200
    assert r.json()["translations"] == [f"TH L{i}" for i in range(120)]
    assert [len(c[1]["lines"]) for c in fakes.calls[1:]] == [50, 50, 20]


def test_gpu_error_502(fakes):
    def boom(_):
        raise RuntimeError("cuda exploded")

    client = TestClient(make_app(boom, fakes.translate, "secret", GLOSSARIES), raise_server_exceptions=False)
    r = client.post("/ocr", json={"image_b64": png_b64()}, headers=AUTH)
    assert r.status_code == 502 and "cuda" not in r.text


def test_empty_token_refused(fakes):
    with pytest.raises(ValueError):
        make_app(fakes.ocr, fakes.translate, "", GLOSSARIES)


@pytest.mark.parametrize("path", ["/openapi.json", "/docs", "/redoc"])
def test_docs_routes_disabled(client, path):
    assert client.get(path).status_code == 404


def test_screen_translation_count_mismatch_502(fakes):
    def short(req):
        return {"translations": [], "cached": [], "elapsed_ms": 0}

    client = TestClient(make_app(fakes.ocr, short, "secret", GLOSSARIES), raise_server_exceptions=False)
    r = client.post("/screen", json={"image_b64": png_b64()}, headers=AUTH)
    assert r.status_code == 502
