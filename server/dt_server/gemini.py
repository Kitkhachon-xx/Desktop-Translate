"""One Gemini call per screenshot: read the English lines and translate them to Thai.

Pure: the HTTP call comes in as `post(url, body) -> httpx.Response` (httpx in modal_app, fakes in tests).
"""
import base64
import io
import json
from collections.abc import Callable

import httpx
from PIL import Image

from dt_contract.models import Box, Glossary, OcrLine

API = "https://generativelanguage.googleapis.com/v1beta/models"

SYSTEM = (
    "You read English text in screenshots of games and manga and translate it into natural Thai, "
    "keeping meaning, tone and character voice. Return one item per printed line of text, in reading order: "
    "never merge lines, even inside one speech bubble. box_2d is [ymin, xmin, ymax, xmax] of that single line, "
    "normalised to 0-1000. When a sentence runs over several lines, translate it as a whole and split the Thai "
    "across those lines so they read naturally in sequence. "
    "Ignore UI decorations, icons and stray symbols that are not words."
)

SCHEMA = {
    "type": "ARRAY",
    "items": {
        "type": "OBJECT",
        "properties": {
            "box_2d": {"type": "ARRAY", "items": {"type": "INTEGER"}},
            "text": {"type": "STRING"},
            "th": {"type": "STRING"},
        },
        "required": ["box_2d", "text", "th"],
    },
}


class QuotaExceeded(Exception):
    pass


def screen(
    image: bytes,
    context: list[str],
    glossary: Glossary | None,
    *,
    post: Callable[[str, dict], httpx.Response],
    model: str,
) -> list[tuple[OcrLine, str]]:
    img = Image.open(io.BytesIO(image))
    w, h = img.size
    prompt = "Read and translate the text in this image."
    if context:
        # For meaning only: re-translating the same frame must still return every visible line.
        prompt += "\nPrevious dialogue, for meaning only (still return every line visible in this image):\n" + "\n".join(context)
    if glossary:
        prompt += "\nUse these names/terms exactly:\n" + "\n".join(f"{en} = {th}" for en, th in glossary.terms.items())
    body = {
        "systemInstruction": {"parts": [{"text": SYSTEM}]},
        "contents": [{"role": "user", "parts": [
            {"inline_data": {"mime_type": Image.MIME[img.format], "data": base64.b64encode(image).decode()}},
            {"text": prompt},
        ]}],
        "generationConfig": {"responseMimeType": "application/json", "responseSchema": SCHEMA, "temperature": 0.2},
    }
    r = post(f"{API}/{model}:generateContent", body)
    if r.status_code == 503:  # "model overloaded" is common on the free tier and usually clears at once
        r = post(f"{API}/{model}:generateContent", body)
    if r.status_code == 429:
        raise QuotaExceeded()
    if r.status_code != 200:
        raise RuntimeError(f"Gemini HTTP {r.status_code}")  # body may echo the prompt; keep it out of logs
    items = json.loads(r.json()["candidates"][0]["content"]["parts"][0]["text"])

    def px(v: int, size: int) -> int:
        return min(max(round(v * size / 1000), 0), size)

    out = []
    for it in items:
        if not it["text"].strip():
            continue
        y0, x0, y1, x1 = it["box_2d"]
        x, y = px(x0, w), px(y0, h)
        box = Box(x=x, y=y, w=max(px(x1, w) - x, 0), h=max(px(y1, h) - y, 0))
        out.append((OcrLine(box=box, text=it["text"], confidence=1.0), it["th"]))  # Gemini gives no score
    return out
