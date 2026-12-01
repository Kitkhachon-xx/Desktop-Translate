import base64
import io
import json

import httpx
import pytest
from PIL import Image

from dt_contract.models import Glossary
from dt_server.gemini import QuotaExceeded, screen


def png(w=200, h=100) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (w, h), "white").save(buf, "PNG")
    return buf.getvalue()


def reply(items, status=200):
    body = {"candidates": [{"content": {"parts": [{"text": json.dumps(items)}]}}]}
    return httpx.Response(status, json=body)


def test_request_carries_image_context_glossary_and_schema():
    seen = []
    glossary = Glossary(id="pgr", name="PGR", terms={"Lucia": "ลูเซีย"})
    screen(png(), ["Earlier line."], glossary, post=lambda url, body: seen.append((url, body)) or reply([]), model="m-1")
    url, body = seen[0]
    assert url.endswith("/models/m-1:generateContent")
    parts = body["contents"][0]["parts"]
    assert base64.b64decode(parts[0]["inline_data"]["data"]) == png()
    assert parts[0]["inline_data"]["mime_type"] == "image/png"
    assert "Earlier line." in parts[1]["text"] and "Lucia = ลูเซีย" in parts[1]["text"]
    assert "do not return them" not in parts[1]["text"]  # re-translating the same frame must return every line
    assert body["generationConfig"]["responseMimeType"] == "application/json"


def test_boxes_scale_from_0_1000_to_pixels_and_clamp():
    items = [
        {"box_2d": [100, 50, 300, 550], "text": "I knew it.", "th": "ฉันรู้อยู่แล้ว"},
        {"box_2d": [900, 900, 1200, 1100], "text": "Edge", "th": "ขอบ"},
        {"box_2d": [0, 0, 10, 10], "text": "  ", "th": ""},  # empty text is dropped
    ]
    out = screen(png(200, 100), [], None, post=lambda u, b: reply(items), model="m")
    assert [(l.text, t) for l, t in out] == [("I knew it.", "ฉันรู้อยู่แล้ว"), ("Edge", "ขอบ")]
    assert out[0][0].box.model_dump() == {"x": 10, "y": 10, "w": 100, "h": 20}
    assert out[1][0].box.model_dump() == {"x": 180, "y": 90, "w": 20, "h": 10}


def test_quota_error_is_distinct():
    with pytest.raises(QuotaExceeded):
        screen(png(), [], None, post=lambda u, b: httpx.Response(429, json={}), model="m")


@pytest.mark.parametrize("resp", [httpx.Response(500, json={}), httpx.Response(200, json={"candidates": []}),
                                  httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "nope"}]}}]})])
def test_backend_errors_raise(resp):
    with pytest.raises(Exception):
        screen(png(), [], None, post=lambda u, b: resp, model="m")


def test_retries_once_on_503():
    calls = []

    def post(url, body):
        calls.append(1)
        return httpx.Response(503, json={}) if len(calls) == 1 else reply([])

    assert screen(png(), [], None, post=post, model="m") == [] and len(calls) == 2
