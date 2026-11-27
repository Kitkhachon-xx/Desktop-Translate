import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from dt_contract.models import Box
from dt_server.ocr import OcrEngine, _poly_to_box, cer, detect_lines

FIXTURES = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "synthetic"
TRUTH = json.loads((FIXTURES / "truth.json").read_text(encoding="utf-8"))


def iou(a: Box, b: Box) -> float:
    ix = max(0, min(a.x + a.w, b.x + b.w) - max(a.x, b.x))
    iy = max(0, min(a.y + a.h, b.y + b.h) - max(a.y, b.y))
    inter = ix * iy
    return inter / (a.w * a.h + b.w * b.h - inter)


def test_cer_basic():
    assert cer("abc", "abd") == pytest.approx(1 / 3)
    assert cer("", "") == 0.0
    assert cer("abc", "abc") == 0.0


def test_blank_image_returns_empty():
    # OcrEngine() would load thai-trocr; detection finding nothing must short-circuit before that.
    assert detect_lines(Image.new("RGB", (800, 600), "white")) == []


def test_engine_blank_image_skips_model():
    # object.__new__ skips __init__, so no weights exist: run() must return before touching the model.
    assert object.__new__(OcrEngine).run(Image.new("RGB", (800, 600), "white")) == []


def test_engine_uses_cpu_without_cuda(monkeypatch):
    # Stub the weight loaders so the real __init__ runs without downloading thai-trocr.
    from unittest.mock import MagicMock

    import transformers

    monkeypatch.setattr("torch.cuda.is_available", lambda: False)
    monkeypatch.setattr(transformers.TrOCRProcessor, "from_pretrained", MagicMock())
    load_model = MagicMock()
    monkeypatch.setattr(transformers.VisionEncoderDecoderModel, "from_pretrained", load_model)
    assert OcrEngine().device == "cpu"
    load_model.return_value.eval.return_value.to.assert_called_once_with("cpu")


def test_engine_on_cuda_leaves_threads_alone(monkeypatch):
    from unittest.mock import MagicMock

    import torch
    import transformers

    monkeypatch.setattr("torch.cuda.is_available", lambda: True)
    monkeypatch.setattr(transformers.TrOCRProcessor, "from_pretrained", MagicMock())
    load_model = MagicMock()
    monkeypatch.setattr(transformers.VisionEncoderDecoderModel, "from_pretrained", load_model)
    set_threads = MagicMock()
    monkeypatch.setattr(torch, "set_num_threads", set_threads)
    assert OcrEngine().device == "cuda"
    load_model.return_value.eval.return_value.to.assert_called_once_with("cuda")
    set_threads.assert_not_called()


def test_poly_to_box_clamps_to_image():
    # RapidOCR already clips its own boxes, so an edge-touching fixture can't fail; test the helper directly.
    poly = np.array([[-3.2, -1.0], [105.7, -1.0], [105.7, 62.4], [-3.2, 62.4]])
    assert _poly_to_box(poly, 100, 50) == Box(x=0, y=0, w=100, h=50)
    assert _poly_to_box(np.array([[120.0, 70.0]] * 4), 100, 50) == Box(x=100, y=50, w=0, h=0)


@pytest.mark.parametrize("name", ["s001.png", "s008.png", "s015.png", "s016.png", "s030.png"])
def test_detect_boxes_cover_truth(name):
    entry = next(e for e in TRUTH if e["file"] == name)
    boxes = detect_lines(Image.open(FIXTURES / name))
    assert boxes == sorted(boxes, key=lambda b: (b.y, b.x))
    for line in entry["lines"]:
        t = Box(**line["box"])
        assert max((iou(t, b) for b in boxes), default=0) >= 0.3, line["text"]


@pytest.mark.slow
def test_cer_on_synthetic():
    engine = OcrEngine()
    scores = {}
    for e in TRUTH:
        lines = engine.run(Image.open(FIXTURES / e["file"]))
        assert all(0 <= l.confidence <= 1 for l in lines)
        pred = " ".join(l.text for l in lines)
        truth = " ".join(l["text"] for l in e["lines"])
        scores[e["file"]] = cer(pred, truth)
    mean = sum(scores.values()) / len(scores)
    print(f"mean CER {mean:.4f}; worst {sorted(scores.items(), key=lambda kv: -kv[1])[:5]}")
    assert mean <= 0.10
