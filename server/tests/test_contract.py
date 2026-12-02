import json
from pathlib import Path

from fastapi.testclient import TestClient

from dt_contract.models import Health, ScreenResponse
from dt_server.api import make_app
from test_api import AUTH, GLOSSARIES, Fake, png_b64

OPENAPI = Path(__file__).resolve().parents[2] / "shared" / "openapi.json"


def test_responses_match_models():
    c = TestClient(make_app(Fake(), "secret", GLOSSARIES))
    Health.model_validate(c.get("/health").json())
    ScreenResponse.model_validate(c.post("/screen", json={"image_b64": png_b64()}, headers=AUTH).json())


def test_openapi_paths_match_contract():
    paths = make_app(Fake(), "secret", GLOSSARIES).openapi()["paths"]
    assert set(paths) == set(json.loads(OPENAPI.read_text(encoding="utf-8"))["paths"])
