"""Calls POST /screen (Gemini) and keeps the last OCR lines as translation context.

Plan B: when Gemini's free quota is used up (429), read the text with Windows OCR here and send only
the lines to POST /translate (typhoon-translate on the server). Every press tries Gemini first again.
"""
import base64
import threading
from collections import deque
from collections.abc import Callable

import httpx

from dt_contract.models import OcrLine, ScreenRequest, ScreenResponse, TranslateRequest, TranslateResponse

HINTS = {
    401: "Invalid API token (check DT_API_TOKEN)",
    404: "Unknown glossary (check DT_GLOSSARY)",
    413: "Region too large, select a smaller one",
    422: "Server rejected the image",
    429: "Free translation quota used up, wait a minute and try again",
}


class ApiError(Exception):
    pass


class QuotaExceeded(ApiError):
    pass


def _windows_ocr(png: bytes) -> list[OcrLine]:
    from dt_desktop.winocr import read_lines  # imported lazily: only Plan B needs the WinRT stack

    return read_lines(png)


class Translator:
    def __init__(self, http: httpx.Client, token: str, glossary_id: str | None,
                 ocr: Callable[[bytes], list[OcrLine]] = _windows_ocr, notice: Callable[[str], None] = lambda m: None):
        self.http, self.token, self.glossary_id = http, token, glossary_id
        self.ocr, self.notice = ocr, notice
        self.context: deque[str] = deque(maxlen=10)  # English lines of earlier calls
        self.noticed = False

    def _post(self, path: str, body: dict | None = None) -> httpx.Response:
        try:
            r = self.http.post(path, json=body, headers={"Authorization": f"Bearer {self.token}"})
        except httpx.TimeoutException:
            raise ApiError("Server timed out (try again)")
        except httpx.HTTPError as e:
            raise ApiError(f"Cannot reach server: {e}")
        if r.status_code == 429:
            raise QuotaExceeded(HINTS[429])
        if r.status_code != 200:
            raise ApiError(f"{HINTS.get(r.status_code, 'Server error')} [{r.status_code}]")
        return r

    def translate(self, png: bytes) -> ScreenResponse:
        req = ScreenRequest(image_b64=base64.b64encode(png).decode(), context=list(self.context),
                            glossary_id=self.glossary_id)
        try:
            resp = ScreenResponse.model_validate_json(self._post("/screen", req.model_dump()).content)
        except QuotaExceeded:
            resp = self._plan_b(png)
        self.context.extend(t for t in (line.text for line in resp.lines) if t not in self.context)  # same frame twice
        return resp

    def _warm(self) -> None:
        try:
            self._post("/warm")
        except ApiError:
            pass  # best effort: /translate starts the GPU anyway

    def _plan_b(self, png: bytes) -> ScreenResponse:
        # Wake the backup GPU without waiting: on an idle gateway /warm alone can take ~10 s.
        threading.Thread(target=self._warm, daemon=True).start()
        if not self.noticed:
            self.noticed = True
            self.notice("Gemini quota used up: using the backup model (the first time takes about 2 minutes)")
        try:
            lines = self.ocr(png)
        except Exception as e:
            raise ApiError(f"Gemini quota used up and Windows OCR failed: {e}")
        if not lines:
            return ScreenResponse(lines=[], translations=[], elapsed_ms=0)
        req = TranslateRequest(lines=[l.text[:500] for l in lines[:50]], context=list(self.context),
                               glossary_id=self.glossary_id)
        try:
            out = TranslateResponse.model_validate_json(self._post("/translate", req.model_dump()).content)
        except ApiError as e:
            raise ApiError(f"Gemini quota used up and the backup model failed: {e}")
        return ScreenResponse(lines=lines[:50], translations=out.translations, elapsed_ms=out.elapsed_ms)
