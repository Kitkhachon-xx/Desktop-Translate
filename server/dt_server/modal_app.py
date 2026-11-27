"""Modal app. Not imported by unit tests; deploy only after user approval (costs credit)."""
import modal

app = modal.App("desktop-translate")
models = modal.Volume.from_name("dt-models", create_if_missing=True)

ocr_image = (
    modal.Image.debian_slim(python_version="3.11")
    # Versions match server/uv.lock, the set the tests ran against.
    .pip_install("torch==2.15.0", index_url="https://download.pytorch.org/whl/cpu")
    .pip_install("rapidocr==3.10.0", "onnxruntime", "transformers==5.24.1", "pillow", "pydantic>=2")
    # HF_HOME: weights download into the Volume once, then load from it. DT_OCR_THREADS matches cpu=2.
    .env({"HF_HOME": "/models/hf", "DT_OCR_THREADS": "2"})
    .add_local_python_source("dt_server", "dt_contract")
)


@app.cls(image=ocr_image, cpu=2, memory=4096, scaledown_window=120, volumes={"/models": models})
class OcrService:
    @modal.enter()
    def load(self):
        from dt_server.ocr import OcrEngine

        self.engine = OcrEngine()
        models.commit()  # persist a first-load download to the Volume

    @modal.method()
    def run(self, image_bytes: bytes) -> list[dict]:
        import io

        from PIL import Image

        return [line.model_dump() for line in self.engine.run(Image.open(io.BytesIO(image_bytes)))]
