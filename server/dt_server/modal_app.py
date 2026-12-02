"""Modal app: one small CPU function. Gemini does OCR + translation, so there is no GPU to cold-start."""
import os
from pathlib import Path

import modal

# .parent chain, not parents[2]: a container may mount this file at /root/modal_app.py, where parents[2] raises.
GLOSSARIES = Path(__file__).resolve().parent.parent.parent / "shared" / "glossaries"
MODEL = os.environ.get("DT_GEMINI_MODEL", "gemini-3.5-flash-lite")  # eval 2026-12-02: CER 0.00, p95 2.4 s, no quota hits

app = modal.App("desktop-translate")

image = (
    modal.Image.debian_slim(python_version="3.11")
    .pip_install("fastapi==0.165.0", "starlette==1.10.0", "pillow==13.0.0", "pydantic==2.14.4", "httpx==0.29.0")
    .env({"DT_GEMINI_MODEL": MODEL})
    .add_local_dir(GLOSSARIES, "/glossaries")
    .add_local_python_source("dt_server", "dt_contract")
)


@app.function(cpu=1, timeout=120, image=image, secrets=[modal.Secret.from_name("dt-auth"), modal.Secret.from_name("gemini")])
@modal.concurrent(max_inputs=8)  # requests mostly wait on Gemini, so one container serves several
@modal.asgi_app()
def web():
    from functools import partial

    import httpx

    from dt_server import gemini
    from dt_server.api import make_app

    http = httpx.Client(timeout=60, headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]})
    screen = partial(gemini.screen, post=lambda url, body: http.post(url, json=body), model=os.environ["DT_GEMINI_MODEL"])
    return make_app(screen, os.environ["DT_API_TOKEN"], Path("/glossaries"))
