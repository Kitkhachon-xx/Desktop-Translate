import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from dt_contract.export import build_openapi
from dt_contract.models import Box, Glossary, OcrLine, ScreenRequest, TranslateRequest

SHARED = Path(__file__).parent.parent


def test_screen_request_context_limit():
    ScreenRequest(image_b64="x", context=["c"] * 10)
    with pytest.raises(ValidationError):
        ScreenRequest(image_b64="x", context=["c"] * 11)


def test_confidence_range():
    with pytest.raises(ValidationError):
        OcrLine(box=Box(x=0, y=0, w=1, h=1), text="hi", confidence=1.5)


def test_box_non_negative():
    with pytest.raises(ValidationError):
        Box(x=-1, y=0, w=1, h=1)


def test_glossary_file_loads():
    g = Glossary.model_validate_json((SHARED / "glossaries" / "pgr.json").read_text(encoding="utf-8"))
    assert g.id == "pgr"
    assert g.terms


def test_openapi_up_to_date():
    committed = (SHARED / "openapi.json").read_text(encoding="utf-8")
    assert build_openapi() == committed
    doc = json.loads(committed)
    assert doc["openapi"].startswith("3.1")
    assert set(doc["paths"]) == {"/screen", "/health", "/translate", "/warm"}


def test_health_schema():
    doc = json.loads((SHARED / "openapi.json").read_text(encoding="utf-8"))
    schema = doc["paths"]["/health"]["get"]["responses"]["200"]["content"]["application/json"]["schema"]
    assert schema == {"$ref": "#/components/schemas/Health"}
    assert doc["components"]["schemas"]["Health"]["properties"]["ok"]["type"] == "boolean"


def test_translate_request_limits():
    TranslateRequest(lines=["a"] * 50, context=["c"] * 10)
    for bad in [dict(lines=[]), dict(lines=["a"] * 51), dict(lines=["x" * 501]), dict(lines=["a"], context=["c"] * 11)]:
        with pytest.raises(ValidationError):
            TranslateRequest(**bad)
