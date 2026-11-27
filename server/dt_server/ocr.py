"""OCR (CUDA when available, else CPU): RapidOCR DBNet line detection -> openthaigpt/thai-trocr line recognition."""
import os
from functools import cache

import torch
from PIL import Image
from rapidocr import RapidOCR

from dt_contract.models import Box, OcrLine

MODEL_ID = "openthaigpt/thai-trocr"
PAD = 4  # px around each detected box before recognition


@cache
def _detector() -> RapidOCR:
    # The DBNet det model ships inside the rapidocr wheel, so this needs no download.
    return RapidOCR(params={"Global.use_cls": False, "Global.use_rec": False, "Global.log_level": "warning"})


def _poly_to_box(p, width: int, height: int) -> Box:
    """4x2 polygon -> axis-aligned Box clamped inside a width x height image."""
    x0, y0 = min(width, max(0, int(p[:, 0].min()))), min(height, max(0, int(p[:, 1].min())))
    x1, y1 = min(width, max(x0, round(p[:, 0].max()))), min(height, max(y0, round(p[:, 1].max())))
    return Box(x=x0, y=y0, w=x1 - x0, h=y1 - y0)


def detect_lines(img: Image.Image) -> list[Box]:
    polys = _detector()(img.convert("RGB")).boxes
    if polys is None:
        return []
    return sorted((_poly_to_box(p, img.width, img.height) for p in polys), key=lambda b: (b.y, b.x))


def cer(pred: str, truth: str) -> float:
    """Levenshtein distance / len(truth); 0.0 when both are empty."""
    prev = list(range(len(truth) + 1))
    for i, p in enumerate(pred, 1):
        cur = [i]
        for j, t in enumerate(truth, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (p != t)))
        prev = cur
    return prev[-1] / len(truth) if truth else float(bool(pred))


class OcrEngine:
    def __init__(self):
        from transformers import TrOCRProcessor, VisionEncoderDecoderModel

        torch.set_num_threads(int(os.environ.get("DT_OCR_THREADS", os.cpu_count() or 1)))  # CPU only
        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        self.processor = TrOCRProcessor.from_pretrained(MODEL_ID)
        self.model = VisionEncoderDecoderModel.from_pretrained(MODEL_ID).eval().to(self.device)

    def run(self, img: Image.Image) -> list[OcrLine]:
        img = img.convert("RGB")
        boxes = detect_lines(img)
        if not boxes:
            return []
        crops = [
            img.crop((max(0, b.x - PAD), max(0, b.y - PAD), min(img.width, b.x + b.w + PAD), min(img.height, b.y + b.h + PAD)))
            for b in boxes
        ]
        pixels = self.processor(images=crops, return_tensors="pt").pixel_values.to(self.device)
        with torch.inference_mode():
            # Greedy by user decision (latency); the model's own generation_config says num_beams=4.
            out = self.model.generate(pixels, num_beams=1, output_scores=True, return_dict_in_generate=True)
            logp = self.model.compute_transition_scores(out.sequences, out.scores, normalize_logits=True)
        tokens = out.sequences[:, -logp.shape[1]:]  # drop decoder start token; aligns with scores
        mask = tokens != self.processor.tokenizer.pad_token_id
        conf = (logp.exp() * mask).sum(1) / mask.sum(1).clamp(min=1)
        texts = self.processor.batch_decode(out.sequences, skip_special_tokens=True)
        return [OcrLine(box=b, text=t.strip(), confidence=float(c)) for b, t, c in zip(boxes, texts, conf)]
