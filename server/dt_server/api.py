"""Public gateway: auth and input checks run here so bad requests never reach (or spend) the Gemini quota.

Pure: the engine comes in as a callable (dt_server.gemini.screen bound in modal_app, fakes in tests).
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
    Glossary,
    Health,
    OcrLine,
    ScreenRequest,
    ScreenResponse,
    TranslateRequest,
    TranslateResponse,
)
from dt_server.gemini import QuotaExceeded
from dt_server.glossary import GlossaryNotFound, load_glossary

MAX_IMAGE_BYTES = 10 * 1024 * 1024


def make_app(
    screen: Callable[[bytes, list[str], Glossary | None], list[tuple[OcrLine, str]]],
    token: str,
    glossary_root: Path,
    translate: Callable[[list[str], list[str], Glossary | None], list[str]] | None = None,
    warm: Callable[[], None] | None = None,
) -> FastAPI:
    """translate/warm are Plan B (backup model for when Gemini's quota is used up); None = not deployed."""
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

    # No unauthenticated schema/docs routes; the contract lives in shared/openapi.json.
    app = FastAPI(title="Desktop-Translate", docs_url=None, redoc_url=None, openapi_url=None)

    @app.exception_handler(QuotaExceeded)
    async def quota(request: Request, exc: QuotaExceeded) -> JSONResponse:
        return JSONResponse({"detail": "translation quota exceeded, try again shortly"}, status_code=429)

    @app.exception_handler(Exception)
    async def backend_failed(request: Request, exc: Exception) -> JSONResponse:
        return JSONResponse({"detail": "translation backend failed"}, status_code=502)

    def find_glossary(glossary_id: str | None) -> Glossary | None:
        try:
            return load_glossary(glossary_id, glossary_root)
        except GlossaryNotFound:
            raise HTTPException(404, f"glossary not found: {glossary_id}")

    def plan_b(fn):
        if fn is None:
            raise HTTPException(503, "backup model not deployed")
        return fn

    @app.get("/health")
    def health() -> Health:
        return Health(ok=True)

    @app.post("/screen", dependencies=[Depends(check_token)])
    def screen_route(req: ScreenRequest) -> ScreenResponse:
        start = time.perf_counter()
        image = decode_image(req.image_b64)
        pairs = screen(image, req.context, find_glossary(req.glossary_id))
        return ScreenResponse(
            lines=[line for line, _ in pairs],
            translations=[th for _, th in pairs],
            elapsed_ms=int((time.perf_counter() - start) * 1000),
        )

    @app.post("/translate", dependencies=[Depends(check_token)])
    def translate_route(req: TranslateRequest) -> TranslateResponse:
        start = time.perf_counter()
        glossary = find_glossary(req.glossary_id)
        out = plan_b(translate)(req.lines, req.context, glossary)
        if len(out) != len(req.lines):
            raise RuntimeError("backup model returned the wrong number of lines")  # -> 502
        return TranslateResponse(translations=out, elapsed_ms=int((time.perf_counter() - start) * 1000))

    @app.post("/warm", dependencies=[Depends(check_token)])
    def warm_route() -> Health:
        plan_b(warm)()  # spawns the GPU container and returns at once
        return Health(ok=True)

    return app
