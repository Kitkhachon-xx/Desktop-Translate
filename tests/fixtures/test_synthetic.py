import json
from pathlib import Path

from PIL import Image

SYNTH = Path(__file__).parent / "synthetic"


def test_truth_matches_files():
    truth = json.loads((SYNTH / "truth.json").read_text(encoding="utf-8"))
    assert len(truth) == 30
    for entry in truth:
        path = SYNTH / entry["file"]
        assert path.is_file(), entry["file"]
        with Image.open(path) as im:
            width, height = im.size
        assert entry["lines"], entry["file"]
        for line in entry["lines"]:
            assert line["text"].strip()
            b = line["box"]
            assert b["w"] > 0 and b["h"] > 0
            assert 0 <= b["x"] and b["x"] + b["w"] <= width, (entry["file"], b)
            assert 0 <= b["y"] and b["y"] + b["h"] <= height, (entry["file"], b)
