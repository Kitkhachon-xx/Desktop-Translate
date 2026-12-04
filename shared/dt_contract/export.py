"""Write the OpenAPI document for the contract to shared/openapi.json.

Run: uv run python -m dt_contract.export
"""
import json
from pathlib import Path

from fastapi import FastAPI

from dt_contract.models import (
    Glossary,
    Health,
    ScreenRequest,
    ScreenResponse,
    TranslateRequest,
    TranslateResponse,
)

OUT = Path(__file__).parent.parent / "openapi.json"

# Route stubs only describe the contract; the real handlers live in server/ and shared/mock/.
app = FastAPI(title="Desktop-Translate API", version="0.1.0")


@app.post("/screen")
def screen(req: ScreenRequest) -> ScreenResponse: ...


@app.get("/health")
def health() -> Health: ...


@app.post("/translate")  # Plan B: text only, translated by the backup model
def translate(req: TranslateRequest) -> TranslateResponse: ...


@app.post("/warm")  # starts the backup model without waiting for it
def warm() -> Health: ...


def build_openapi() -> str:
    doc = app.openapi()
    # Glossary is file-only (no route), so add its schema by hand for clients.
    doc["components"]["schemas"]["Glossary"] = Glossary.model_json_schema()
    return json.dumps(doc, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def main() -> None:
    OUT.write_text(build_openapi(), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
