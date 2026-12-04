"""Modal app: a small CPU gateway (Gemini does OCR + translation) plus Plan B, a T4 running
typhoon-translate for when Gemini's free quota is used up (the PC app then does OCR itself)."""
import os
from pathlib import Path

import modal

# .parent chain, not parents[2]: a container may mount this file at /root/modal_app.py, where parents[2] raises.
GLOSSARIES = Path(__file__).resolve().parent.parent.parent / "shared" / "glossaries"
MODEL = os.environ.get("DT_GEMINI_MODEL", "gemini-3.5-flash-lite")  # eval 2026-12-02: CER 0.00, p95 2.4 s, no quota hits

TYPHOON = "typhoon-ai/typhoon-translate1.5-4b"

app = modal.App("desktop-translate")
models = modal.Volume.from_name("dt-models", create_if_missing=True)  # Typhoon weights, downloaded once

gpu_image = (
    modal.Image.debian_slim(python_version="3.11")
    .apt_install("build-essential")  # Triton compiles its CUDA helper with the system cc on first use
    .pip_install("vllm==0.34.0", "transformers==5.22.2", "pydantic==2.14.4")
    .env({"HF_HOME": "/models/hf", "VLLM_CACHE_ROOT": "/models/vllm"})
)


# Plan B only: one T4, scales to zero after 2 idle minutes, never more than one container.
@app.cls(image=gpu_image, gpu="T4", max_containers=1, scaledown_window=120, volumes={"/models": models},
         timeout=300, startup_timeout=900)
class TyphoonService:
    @modal.enter()
    def load(self):
        from vllm import LLM, SamplingParams

        # T4 (Turing) has no bf16; fp16 fits the 4B model (~8 GB) with room for the KV cache.
        self.llm = LLM(model=TYPHOON, dtype="half", max_model_len=4096, gpu_memory_utilization=0.85, download_dir="/models")
        self.params = SamplingParams(temperature=0.2, max_tokens=1024)
        models.commit()

    @modal.method()
    def generate(self, prompt: str) -> str:
        return self.llm.chat([{"role": "user", "content": prompt}], self.params)[0].outputs[0].text

    @modal.method()
    def warm(self) -> None:
        pass  # calling it is enough: the container start runs load()

image = (
    modal.Image.debian_slim(python_version="3.11")
    .pip_install("fastapi==0.165.0", "starlette==1.10.0", "pillow==13.0.0", "pydantic==2.14.4", "httpx==0.29.0")
    .env({"DT_GEMINI_MODEL": MODEL})
    .add_local_dir(GLOSSARIES, "/glossaries")
    .add_local_python_source("dt_server", "dt_contract")
)


# timeout 900: a Plan B /translate may wait for a T4 cold start (clients follow Modal's 303 past 150 s).
@app.function(cpu=1, timeout=900, image=image, secrets=[modal.Secret.from_name("dt-auth"), modal.Secret.from_name("gemini")])
@modal.concurrent(max_inputs=8)  # requests mostly wait on Gemini, so one container serves several
@modal.asgi_app()
def web():
    from functools import partial

    import httpx

    from dt_server import gemini, typhoon
    from dt_server.api import make_app

    http = httpx.Client(timeout=60, headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]})
    screen = partial(gemini.screen, post=lambda url, body: http.post(url, json=body), model=os.environ["DT_GEMINI_MODEL"])
    backup = TyphoonService()

    def translate(lines, context, glossary):
        return typhoon.translate(lines, context, glossary, backup.generate.remote)

    return make_app(screen, os.environ["DT_API_TOKEN"], Path("/glossaries"),
                    translate=translate, warm=lambda: backup.warm.spawn())
