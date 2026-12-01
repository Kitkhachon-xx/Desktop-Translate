"""Modal app. Not imported by unit tests; deploy only after user approval (costs credit)."""
from pathlib import Path

import modal

# .parent chain, not parents[2]: a container may mount this file at /root/modal_app.py, where parents[2] raises.
GLOSSARIES = Path(__file__).resolve().parent.parent.parent / "shared" / "glossaries"

app = modal.App("desktop-translate")
models = modal.Volume.from_name("dt-models", create_if_missing=True)
# shortcut: one Dict round trip per line (up to 50 per request), batch the lookups if Task 9 latency shows it.
cache = modal.Dict.from_name("dt-translate-cache", create_if_missing=True)

# T4 (Turing): no FP8 and 16 GB, so the 3B model in fp16 (~6.5 GB) leaves room for thai-trocr.
LLM_ID = "typhoon-ai/llama3.2-typhoon2-3b-instruct"
MODEL_REV = "typhoon2-3b-fp16-v1"  # part of every cache key: bump when the prompt or model changes

gpu_image = (
    modal.Image.debian_slim(python_version="3.11")
    .apt_install("build-essential")  # Triton compiles its CUDA driver helper with the system cc on first use
    # vllm 0.34.0 pins torch==2.14.0 and transformers<5.23; 5.22.2 also runs thai-trocr (uv pip compile, linux/py3.11).
    .pip_install("vllm==0.34.0", "transformers==5.22.2", "rapidocr==3.10.0", "onnxruntime==1.32.0", "pillow==13.0.0", "pydantic==2.14.4")
    # weights and vLLM compile caches land in the Volume once, then load from it
    .env({"HF_HOME": "/models/hf", "VLLM_CACHE_ROOT": "/models/vllm"})
    .add_local_dir(GLOSSARIES, "/glossaries")
    .add_local_python_source("dt_server", "dt_contract")
)


# One T4 serves OCR and translation; never add a second GPU class.
@app.cls(image=gpu_image, gpu="T4", max_containers=1, scaledown_window=120, volumes={"/models": models},
    # cpu=2: DBNet detection runs on CPU; startup_timeout covers the first weight download + vLLM compile.
    cpu=2.0, timeout=600, startup_timeout=1200)
class GpuService:
    @modal.enter()
    def load(self):
        from vllm import LLM

        from dt_server.ocr import OcrEngine

        # vLLM first so it takes its 80% of a still-empty GPU; thai-trocr fits in the remaining headroom.
        # 8192/4096: 50 Thai lines + context fit in one reply without truncating the JSON.
        self.llm = LLM(model=LLM_ID, dtype="half", download_dir="/models", max_model_len=8192, gpu_memory_utilization=0.80)
        self.engine = OcrEngine()
        models.commit()  # persist a first-load download to the Volume

    @modal.method()
    def ocr(self, image_bytes: bytes) -> list[dict]:
        from io import BytesIO

        from PIL import Image

        return [line.model_dump() for line in self.engine.run(Image.open(BytesIO(image_bytes)))]

    @modal.method()
    def translate(self, req_json: dict) -> dict:
        from vllm import SamplingParams

        from dt_contract.models import TranslateRequest
        from dt_server.translator import translate_lines

        req = TranslateRequest.model_validate(req_json)
        # ~160 tokens per Thai line + JSON overhead; a runaway reply can't burn 4096 tokens on one line.
        params = SamplingParams(temperature=0.2, max_tokens=min(4096, 256 + 160 * len(req.lines)))

        def generate(messages: list[dict]) -> str:
            return self.llm.chat(messages, params)[0].outputs[0].text

        return translate_lines(req, generate, cache, Path("/glossaries"), MODEL_REV).model_dump()


# Light CPU image for the public gateway: no vllm/torch, so cold starts stay cheap.
web_image = (
    modal.Image.debian_slim(python_version="3.11")
    .pip_install("fastapi==0.165.0", "starlette==1.10.0", "pillow==13.0.0", "pydantic==2.14.4")
    .add_local_dir(GLOSSARIES, "/glossaries")
    .add_local_python_source("dt_server", "dt_contract")
)


@app.function(cpu=1, timeout=600, image=web_image, secrets=[modal.Secret.from_name("dt-auth")])
@modal.asgi_app()
def web():
    import os

    from dt_server.api import make_app

    gpu = GpuService()
    return make_app(gpu.ocr.remote, gpu.translate.remote, os.environ["DT_API_TOKEN"], Path("/glossaries"))
