"""CPU OCR: RapidOCR DBNet line detection -> openthaigpt/thai-trocr line recognition."""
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


def detect_lines(img: Image.Image) -> list[Box]:
    polys = _detector()(img.convert("RGB")).boxes
    if polys is None:
        return []
    boxes = []
    for p in polys:  # each p is a 4x2 polygon in original-image pixels
        x0, y0 = (max(0, int(v)) for v in p.min(axis=0))
        x1, y1 = (int(round(v)) for v in p.max(axis=0))
        boxes.append(Box(x=x0, y=y0, w=x1 - x0, h=y1 - y0))
    return sorted(boxes, key=lambda b: (b.y, b.x))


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

        self.processor = TrOCRProcessor.from_pretrained(MODEL_ID)
        self.model = VisionEncoderDecoderModel.from_pretrained(MODEL_ID).eval()

    def run(self, img: Image.Image) -> list[OcrLine]:
        img = img.convert("RGB")
        boxes = detect_lines(img)
        if not boxes:
            return []
        crops = [
            img.crop((max(0, b.x - PAD), max(0, b.y - PAD), min(img.width, b.x + b.w + PAD), min(img.height, b.y + b.h + PAD)))
            for b in boxes
        ]
        pixels = self.processor(images=crops, return_tensors="pt").pixel_values
        with torch.inference_mode():
            out = self.model.generate(pixels, output_scores=True, return_dict_in_generate=True)
            # Model's generation_config uses beam search (num_beams=4), whose scores are already log-softmaxed.
            logp = self.model.compute_transition_scores(out.sequences, out.scores, out.beam_indices)
        tokens = out.sequences[:, -logp.shape[1]:]  # drop decoder start token; aligns with scores
        mask = tokens != self.processor.tokenizer.pad_token_id
        conf = (logp.exp() * mask).sum(1) / mask.sum(1).clamp(min=1)
        texts = self.processor.batch_decode(out.sequences, skip_special_tokens=True)
        return [OcrLine(box=b, text=t.strip(), confidence=float(c)) for b, t, c in zip(boxes, texts, conf)]
