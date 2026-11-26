"""Canned stand-in for the real server: same routes, auth and models, no OCR/LLM cost."""
import base64
import binascii
import io
import os

from fastapi import Depends, FastAPI, Header, HTTPException
from PIL import Image, UnidentifiedImageError

from dt_contract.models import (
    Box,
    Health,
    OcrLine,
    OcrRequest,
    OcrResponse,
    ScreenRequest,
    ScreenResponse,
    TranslateRequest,
    TranslateResponse,
)


def check_token(authorization: str | None = Header(None)) -> None:
    # Read env per request so tests (and a running mock) can change it.
    if authorization != f"Bearer {os.environ.get('DT_API_TOKEN', 'dev-token')}":
        raise HTTPException(401, "invalid or missing token")


app = FastAPI(title="Desktop-Translate mock")
auth = [Depends(check_token)]


def canned_lines(image_b64: str) -> list[OcrLine]:
    try:
        w, h = Image.open(io.BytesIO(base64.b64decode(image_b64, validate=True))).size
    except (binascii.Error, UnidentifiedImageError, ValueError):
        raise HTTPException(422, "image_b64 is not a base64-encoded image")
    return [OcrLine(box=Box(x=0, y=0, w=w, h=h), text="HELLO", confidence=1.0)]


@app.get("/health")
def health() -> Health:
    return Health(ok=True)


@app.post("/ocr", dependencies=auth)
def ocr(req: OcrRequest) -> OcrResponse:
    return OcrResponse(lines=canned_lines(req.image_b64), elapsed_ms=0)


@app.post("/translate", dependencies=auth)
def translate(req: TranslateRequest) -> TranslateResponse:
    return TranslateResponse(
        translations=[f"[TH] {line}" for line in req.lines],
        cached=[False] * len(req.lines),
        elapsed_ms=0,
    )


@app.post("/screen", dependencies=auth)
def screen(req: ScreenRequest) -> ScreenResponse:
    lines = canned_lines(req.image_b64)
    return ScreenResponse(
        lines=lines, translations=[f"[TH] {l.text}" for l in lines], elapsed_ms=0
    )
