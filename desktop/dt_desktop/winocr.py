"""Plan B OCR: Windows' built-in OCR engine (offline, free) reads the English lines and their boxes."""
import asyncio

from winrt.windows.globalization import Language
from winrt.windows.graphics.imaging import BitmapDecoder
from winrt.windows.media.ocr import OcrEngine
from winrt.windows.storage.streams import DataWriter, InMemoryRandomAccessStream

from dt_contract.models import Box, OcrLine


async def _read(png: bytes) -> list[OcrLine]:
    stream = InMemoryRandomAccessStream()
    writer = DataWriter(stream)
    writer.write_bytes(png)
    await writer.store_async()
    stream.seek(0)
    bitmap = await (await BitmapDecoder.create_async(stream)).get_software_bitmap_async()
    engine = OcrEngine.try_create_from_language(Language("en-US"))
    if engine is None:
        raise RuntimeError("Windows OCR for English is not installed (Settings > Time & language > Language)")
    out = []
    for line in (await engine.recognize_async(bitmap)).lines:
        rects = [w.bounding_rect for w in line.words]
        x0, y0 = min(r.x for r in rects), min(r.y for r in rects)
        x1, y1 = max(r.x + r.width for r in rects), max(r.y + r.height for r in rects)
        box = Box(x=round(x0), y=round(y0), w=round(x1 - x0), h=round(y1 - y0))
        out.append(OcrLine(box=box, text=line.text, confidence=1.0))  # Windows OCR gives no score
    return out


def read_lines(png: bytes) -> list[OcrLine]:
    """Runs on the worker thread, so a private event loop is fine."""
    return asyncio.run(_read(png))
