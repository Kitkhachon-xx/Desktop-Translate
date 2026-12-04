import io
import json
import time

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from dt_desktop.client import ApiError, Translator
from mock.mock_server import app


def png(w=40, h=20) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (w, h), "white").save(buf, "PNG")
    return buf.getvalue()


def fake(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler), base_url="http://x")


def echo_server(seen):
    def handler(req):
        seen.append(req)
        line = {"box": {"x": 0, "y": 0, "w": 1, "h": 1}, "text": f"L{len(seen)}", "confidence": 1}
        return httpx.Response(200, json={"lines": [line], "translations": ["t"], "elapsed_ms": 0})
    return handler


def test_translate_against_mock():
    resp = Translator(TestClient(app), "dev-token", "pgr").translate(png())
    assert resp.translations == ["[TH] HELLO"]
    assert (resp.lines[0].box.w, resp.lines[0].box.h) == (40, 20)


def test_wrong_token_against_mock_is_readable():
    with pytest.raises(ApiError, match="token"):
        Translator(TestClient(app), "nope", None).translate(png())


def test_sends_bearer_glossary_and_previous_lines_as_context():
    seen = []
    t = Translator(fake(echo_server(seen)), "tok", "pgr")
    t.translate(b"a")
    t.translate(b"b")
    first, second = (json.loads(r.content) for r in seen)
    assert seen[1].headers["authorization"] == "Bearer tok"
    assert seen[1].url.path == "/screen"
    assert first["context"] == [] and second["context"] == ["L1"]
    assert second["glossary_id"] == "pgr"


def test_context_keeps_last_10_lines_and_clears():
    seen = []
    t = Translator(fake(echo_server(seen)), "tok", None)
    for _ in range(12):
        t.translate(b"a")
    assert list(t.context) == [f"L{i}" for i in range(3, 13)]
    t.context.clear()
    t.translate(b"a")
    assert json.loads(seen[-1].content)["context"] == []


def test_retranslating_same_frame_does_not_repeat_context():
    same = {"box": {"x": 0, "y": 0, "w": 1, "h": 1}, "text": "Hi.", "confidence": 1}
    t = Translator(fake(lambda req: httpx.Response(200, json={"lines": [same], "translations": ["t"], "elapsed_ms": 0})), "tok", None)
    t.translate(b"a")
    t.translate(b"a")
    assert list(t.context) == ["Hi."]


@pytest.mark.parametrize("status,needle", [
    (401, "token"), (404, "glossary"), (413, "too large"), (422, "rejected"), (502, "502"),  # 429 -> Plan B, see below
])
def test_http_errors_map_to_readable_message(status, needle):
    t = Translator(fake(lambda req: httpx.Response(status, json={"detail": "x"})), "tok", "pgr")
    with pytest.raises(ApiError, match=needle):
        t.translate(b"a")
    assert not t.context  # failed calls add no context


@pytest.mark.parametrize("exc,needle", [
    (httpx.ReadTimeout("slow"), "timed out"), (httpx.ConnectError("refused"), "reach"),
])
def test_network_errors_map_to_readable_message(exc, needle):
    def handler(req):
        raise exc
    with pytest.raises(ApiError, match=needle):
        Translator(fake(handler), "tok", None).translate(b"a")


def quota_server(seen):
    def handler(req):
        seen.append(req.url.path)
        if req.url.path == "/screen":
            return httpx.Response(429, json={"detail": "quota"})
        if req.url.path == "/warm":
            return httpx.Response(200, json={"ok": True})
        lines = json.loads(req.content)["lines"]
        return httpx.Response(200, json={"translations": [f"TH {l}" for l in lines], "elapsed_ms": 0})
    return handler


def ocr_line(text, y):
    from dt_contract.models import Box, OcrLine
    return OcrLine(box=Box(x=0, y=y, w=10, h=5), text=text, confidence=1.0)


def test_quota_falls_back_to_local_ocr_and_backup_model():
    seen, notes = [], []
    t = Translator(fake(quota_server(seen)), "tok", "pgr", ocr=lambda png: [ocr_line("Hi.", 0), ocr_line("Bye.", 9)],
                   notice=notes.append)
    resp = t.translate(b"png")
    assert [l.text for l in resp.lines] == ["Hi.", "Bye."] and resp.translations == ["TH Hi.", "TH Bye."]
    time.sleep(0.2)  # /warm runs on a background thread
    assert sorted(seen) == ["/screen", "/translate", "/warm"] and list(t.context) == ["Hi.", "Bye."]
    t.translate(b"png")
    assert len(notes) == 1  # the "starting backup model" notice is shown once, not on every press


def test_quota_with_no_text_skips_backup_call():
    seen = []
    resp = Translator(fake(quota_server(seen)), "tok", None, ocr=lambda png: []).translate(b"png")
    assert resp.lines == [] and resp.translations == [] and "/translate" not in seen


def test_backup_errors_are_readable():
    def handler(req):
        return httpx.Response(429, json={}) if req.url.path == "/screen" else httpx.Response(503, json={})
    t = Translator(fake(handler), "tok", None, ocr=lambda png: [ocr_line("Hi.", 0)])
    with pytest.raises(ApiError, match="backup"):
        t.translate(b"png")


def test_ocr_failure_is_readable():
    def broken(png):
        raise RuntimeError("no English OCR")
    t = Translator(fake(quota_server([])), "tok", None, ocr=broken)
    with pytest.raises(ApiError, match="Windows OCR failed"):
        t.translate(b"png")
