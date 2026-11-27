import json
import os
import re
import time
from pathlib import Path

import pytest

from dt_contract.models import TranslateRequest, TranslateResponse
from dt_server.cache import cache_key
from dt_server.translator import translate_lines

ROOT = Path(__file__).resolve().parents[2] / "shared" / "glossaries"
REV = "test-rev"


def sent_lines(messages: list[dict]) -> list[str]:
    return re.findall(r"^\d+\. (.*)$", messages[-1]["content"], re.M)


def fake_generate(calls: list[list[str]] | None = None):
    """Valid JSON reply: "TH:<line>" for each numbered line."""
    def generate(messages):
        lines = sent_lines(messages)
        if calls is not None:
            calls.append(lines)
        return json.dumps({"t": [f"TH:{line}" for line in lines]})
    return generate


def boom(messages):
    raise AssertionError("generate must not be called")


def test_all_cached_skips_generate():
    cache = {cache_key("a", None, REV): "ก", cache_key("b", None, REV): "ข"}
    out = translate_lines(TranslateRequest(lines=["a", "b"]), boom, cache, ROOT, REV)
    assert out.translations == ["ก", "ข"] and out.cached == [True, True]


def test_misaligned_output_falls_back_per_line():
    calls = []
    good = fake_generate(calls)

    def generate(messages):
        if len(sent_lines(messages)) > 1:
            calls.append(sent_lines(messages))
            return '{"t": ["only one"]}'
        return good(messages)

    cache = {cache_key("b", None, REV): "ข"}
    out = translate_lines(TranslateRequest(lines=["a", "b", "c"]), generate, cache, ROOT, REV)
    assert out.translations == ["TH:a", "ข", "TH:c"]
    assert out.cached == [False, True, False]
    assert calls == [["a", "c"], ["a"], ["c"]]  # only misses go out, then one retry per line


def test_single_line_failure_returns_source():
    cache = {}
    out = translate_lines(TranslateRequest(lines=["Hello", "World"]), lambda m: "sorry", cache, ROOT, REV)
    assert out.translations == ["Hello", "World"] and out.cached == [False, False]
    assert cache == {}  # failures are not cached


def test_cache_written():
    cache = {}
    req = TranslateRequest(lines=["Lucia attacks"], glossary_id="pgr")
    translate_lines(req, fake_generate(), cache, ROOT, REV)
    assert cache == {cache_key("Lucia attacks", "pgr", REV): "TH:Lucia attacks"}
    again = translate_lines(req, boom, cache, ROOT, REV)
    assert again.translations == ["TH:Lucia attacks"] and again.cached == [True]


def test_internal_newlines_collapsed():
    calls = []
    cache = {}
    out = translate_lines(TranslateRequest(lines=["Hello\nworld  !", "x"]), fake_generate(calls), cache, ROOT, REV)
    assert calls == [["Hello world !", "x"]]  # a raw newline would break the numbered list
    assert out.translations == ["TH:Hello world !", "TH:x"]
    assert cache_key("Hello world !", None, REV) in cache


@pytest.mark.modal
@pytest.mark.skipif(os.environ.get("DT_RUN_MODAL") != "1", reason="costs Modal credit; needs user approval")
def test_modal_smoke():
    import modal

    svc = modal.Cls.from_name("desktop-translate", "GpuService")()
    req = TranslateRequest(lines=["Lucia, the Construct is approaching!", "Retreat to the Babylonia now."], glossary_id="pgr")
    start = time.perf_counter()
    out = TranslateResponse.model_validate(svc.translate.remote(req.model_dump()))
    print(f"translate wall time: {time.perf_counter() - start:.1f}s, server elapsed_ms={out.elapsed_ms}")
    assert len(out.translations) == 2
    assert all(re.search("[฀-๿]", t) for t in out.translations)  # Thai script, not the English fallback
