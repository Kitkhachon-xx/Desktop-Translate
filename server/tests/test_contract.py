import json
from pathlib import Path

from fastapi.testclient import TestClient

from dt_contract.models import Health, OcrResponse, ScreenResponse, TranslateResponse
from dt_server.api import make_app
from test_api import AUTH, GLOSSARIES, Fakes, png_b64

OPENAPI = Path(__file__).resolve().parents[2] / "shared" / "openapi.json"


def test_responses_match_models():
    f = Fakes()
    c = TestClient(make_app(f.ocr, f.translate, "secret", GLOSSARIES))
    Health.model_validate(c.get("/health").json())
    OcrResponse.model_validate(c.post("/ocr", json={"image_b64": png_b64()}, headers=AUTH).json())
    TranslateResponse.model_validate(c.post("/translate", json={"lines": ["hi"]}, headers=AUTH).json())
    ScreenResponse.model_validate(c.post("/screen", json={"image_b64": png_b64()}, headers=AUTH).json())


def test_openapi_paths_match_contract():
    f = Fakes()
    paths = make_app(f.ocr, f.translate, "secret", GLOSSARIES).openapi()["paths"]
    assert set(paths) == set(json.loads(OPENAPI.read_text(encoding="utf-8"))["paths"])
