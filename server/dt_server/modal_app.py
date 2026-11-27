"""Modal app. Not imported by unit tests; deploy only after user approval (costs credit)."""
import modal

app = modal.App("desktop-translate")
models = modal.Volume.from_name("dt-models", create_if_missing=True)
# OCR is served by Task 7's GpuService.ocr on the shared L4 (thai-trocr on CUDA).
