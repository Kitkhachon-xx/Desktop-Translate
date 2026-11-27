"""Translate lines with a cache and one batched LLM call. Pure: the LLM comes in as `generate`."""
import time
from collections.abc import Callable, MutableMapping
from pathlib import Path

from dt_contract.models import TranslateRequest, TranslateResponse
from dt_server.cache import cache_key
from dt_server.glossary import load_glossary
from dt_server.prompt import build_messages, parse_output


def translate_lines(
    req: TranslateRequest,
    generate: Callable[[list[dict]], str],
    cache: MutableMapping[str, str],
    glossary_root: Path,
    model_rev: str,
) -> TranslateResponse:
    start = time.perf_counter()
    glossary = load_glossary(req.glossary_id, glossary_root)
    # OCR lines can hold newlines, which would break the numbered-list prompt.
    lines = [" ".join(line.split()) for line in req.lines]
    keys = [cache_key(line, req.glossary_id, model_rev) for line in lines]
    out = [cache.get(k) for k in keys]
    cached = [t is not None for t in out]
    miss = [i for i, t in enumerate(out) if t is None]

    def ask(idx: list[int]) -> list[str] | None:
        return parse_output(generate(build_messages([lines[i] for i in idx], req.context, glossary)), len(idx))

    batch = ask(miss) if miss else None
    for j, i in enumerate(miss):
        t = batch[j] if batch else (ask([i]) or [None])[0]
        if t is None:
            out[i] = req.lines[i]  # give the English back rather than fail the whole request
        else:
            out[i] = cache[keys[i]] = t
    return TranslateResponse(translations=out, cached=cached, elapsed_ms=int((time.perf_counter() - start) * 1000))
