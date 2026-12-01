"""Public CPU gateway: auth and input checks run here so bad requests never wake the GPU.

Pure: engines come in as callables (GpuService().*.remote in modal_app, fakes in tests). Must not import dt_server.ocr (torch).
"""
import base64
import binascii
import hmac
import io
import time
from collections.abc import Callable
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from PIL import Image

from dt_contract.models import (
    Health,
    OcrLine,
    OcrRequest,
    OcrResponse,
    ScreenRequest,
    ScreenResponse,
    TranslateRequest,
    TranslateResponse,
)
from dt_server.glossary import GlossaryNotFound, load_glossary

MAX_IMAGE_BYTES = 10 * 1024 * 1024
MAX_LINES = 50  # TranslateRequest.lines max_length


def make_app(
    ocr: Callable[[bytes], list[dict]],
    translate: Callable[[dict], dict],
    token: str,
    glossary_root: Path,
) -> FastAPI:
    if not token:
        raise ValueError("empty API token")  # "Bearer " would otherwise authenticate
    expected = f"Bearer {token}".encode()

    def check_token(authorization: str = Header("")) -> None:
        if not hmac.compare_digest(authorization.encode(), expected):
            raise HTTPException(401, "invalid or missing token", headers={"WWW-Authenticate": "Bearer"})

    def decode_image(image_b64: str) -> bytes:
        try:
            data = base64.b64decode(image_b64, validate=True)
        except (binascii.Error, ValueError):
            raise HTTPException(422, "image_b64 is not valid base64")
        if len(data) > MAX_IMAGE_BYTES:
            raise HTTPException(413, "image larger than 10 MB")
        try:
            Image.open(io.BytesIO(data)).verify()
        except Exception:
            raise HTTPException(422, "not an image")
        return data

    def check_glossary(glossary_id: str | None) -> None:
        try:
            load_glossary(glossary_id, glossary_root)
        except GlossaryNotFound:
            raise HTTPException(404, f"glossary not found: {glossary_id}")

    def ms(start: float) -> int:
        return int((time.perf_counter() - start) * 1000)

    # No unauthenticated schema/docs routes; the contract lives in shared/openapi.json.
    app = FastAPI(title="Desktop-Translate", docs_url=None, redoc_url=None, openapi_url=None)
    auth = [Depends(check_token)]

    @app.exception_handler(Exception)
    async def gpu_failed(request: Request, exc: Exception) -> JSONResponse:
        return JSONResponse({"detail": "translation backend failed"}, status_code=502)

    @app.get("/health")
    def health() -> Health:
        return Health(ok=True)

    @app.post("/ocr", dependencies=auth)
    def ocr_route(req: OcrRequest) -> OcrResponse:
        start = time.perf_counter()
        lines = ocr(decode_image(req.image_b64))
        return OcrResponse(lines=lines, elapsed_ms=ms(start))

    @app.post("/translate", dependencies=auth)
    def translate_route(req: TranslateRequest) -> TranslateResponse:
        start = time.perf_counter()
        check_glossary(req.glossary_id)
        out = TranslateResponse.model_validate(translate(req.model_dump()))
        return out.model_copy(update={"elapsed_ms": ms(start)})

    @app.post("/screen", dependencies=auth)
    def screen_route(req: ScreenRequest) -> ScreenResponse:
        start = time.perf_counter()
        image = decode_image(req.image_b64)
        check_glossary(req.glossary_id)
        lines = [OcrLine.model_validate(line) for line in ocr(image)]
        texts = [line.text for line in lines]
        translations: list[str] = []
        for i in range(0, len(texts), MAX_LINES):
            chunk = TranslateRequest(lines=texts[i : i + MAX_LINES], context=req.context, glossary_id=req.glossary_id)
            translations += translate(chunk.model_dump())["translations"]
        if len(translations) != len(lines):
            raise RuntimeError("translation count does not match OCR lines")  # -> 502
        return ScreenResponse(lines=lines, translations=translations, elapsed_ms=ms(start))

    return app
