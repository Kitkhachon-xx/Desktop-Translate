"""Calls POST /screen and keeps the last OCR lines as translation context."""
import base64
from collections import deque

import httpx

from dt_contract.models import ScreenRequest, ScreenResponse

HINTS = {
    401: "Invalid API token (check DT_API_TOKEN)",
    404: "Unknown glossary (check DT_GLOSSARY)",
    413: "Region too large, select a smaller one",
    422: "Server rejected the image",
    429: "Free translation quota used up, wait a minute and try again",
}


class ApiError(Exception):
    pass


class Translator:
    def __init__(self, http: httpx.Client, token: str, glossary_id: str | None):
        self.http, self.token, self.glossary_id = http, token, glossary_id
        self.context: deque[str] = deque(maxlen=10)  # English lines of earlier calls

    def translate(self, png: bytes) -> ScreenResponse:
        req = ScreenRequest(
            image_b64=base64.b64encode(png).decode(),
            context=list(self.context),
            glossary_id=self.glossary_id,
        )
        try:
            r = self.http.post(
                "/screen", json=req.model_dump(), headers={"Authorization": f"Bearer {self.token}"}
            )
        except httpx.TimeoutException:
            raise ApiError("Server timed out (try again)")
        except httpx.HTTPError as e:
            raise ApiError(f"Cannot reach server: {e}")
        if r.status_code != 200:
            raise ApiError(f"{HINTS.get(r.status_code, 'Server error')} [{r.status_code}]")
        resp = ScreenResponse.model_validate_json(r.content)
        self.context.extend(t for t in (line.text for line in resp.lines) if t not in self.context)  # same frame twice
        return resp
