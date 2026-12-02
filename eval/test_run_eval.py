import socket
import sys
import threading
import time
from pathlib import Path

import pytest
import uvicorn

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "shared"))  # mock/ is not part of the installed dt-contract package

import run_eval  # noqa: E402
from mock.mock_server import app  # noqa: E402


@pytest.fixture(scope="module")
def mock_url():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True


def test_iou():
    assert run_eval.iou({"x": 0, "y": 0, "w": 10, "h": 10}, {"x": 0, "y": 0, "w": 10, "h": 10}) == 1.0
    assert run_eval.iou({"x": 0, "y": 0, "w": 10, "h": 10}, {"x": 5, "y": 0, "w": 10, "h": 10}) == pytest.approx(1 / 3)
    assert run_eval.iou({"x": 0, "y": 0, "w": 10, "h": 10}, {"x": 20, "y": 0, "w": 10, "h": 10}) == 0.0


def test_image_cer_matches_by_iou():
    truth = [{"box": {"x": 0, "y": 0, "w": 100, "h": 20}, "text": "abc"},
             {"box": {"x": 0, "y": 50, "w": 100, "h": 20}, "text": "xyz"}]
    pred = [{"box": {"x": 2, "y": 50, "w": 100, "h": 20}, "text": "xyz"},
            {"box": {"x": 0, "y": 1, "w": 100, "h": 20}, "text": "abd"}]
    assert run_eval.image_cer(pred, truth) == pytest.approx((1 / 3 + 0) / 2)
    assert run_eval.image_cer([], truth) == 1.0  # unmatched truth lines count 1.0


def test_gate_fails_on_mock(mock_url, tmp_path, monkeypatch):
    monkeypatch.setenv("DT_API_TOKEN", "dev-token")
    code = run_eval.main(["--url", mock_url, "--token-env", "DT_API_TOKEN", "--set", "synthetic",
                          "--out-dir", str(tmp_path), "--pace", "0"])
    assert code != 0  # mock always answers "HELLO" over the whole image -> CER 1.0
    [report] = tmp_path.glob("*-synthetic.md")
    text = report.read_text(encoding="utf-8")
    assert "Mean CER" in text and "FAIL" in text and "127.0.0.1" in text
    assert "dev-token" not in text


def test_missing_truth_exits_2(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("DT_API_TOKEN", "dev-token")
    monkeypatch.setattr(run_eval, "ROOT", tmp_path)  # no tests/fixtures/real/truth.json here
    assert run_eval.main(["--url", "http://127.0.0.1:9", "--set", "real", "--out-dir", str(tmp_path)]) == 2
    assert "truth.json" in capsys.readouterr().err
