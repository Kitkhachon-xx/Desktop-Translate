"""Eval gate for POST /screen: box-matched CER + client-side latency over a fixture set.

Usage: run_eval.py --url URL --token-env DT_API_TOKEN --set synthetic|real [--pace SECONDS]
Latency is measured over one kept-alive connection, like the PC app.
Exits non-zero if mean CER > 0.10, warm p95 > 3000 ms, or any request failed.
"""
import argparse
import base64
import datetime
import json
import math
import os
import sys
import time
import urllib.parse
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))
from dt_server.metrics import cer  # noqa: E402

MAX_CER, MAX_P95_MS, MIN_IOU = 0.10, 3000, 0.3


def iou(a: dict, b: dict) -> float:
    w = min(a["x"] + a["w"], b["x"] + b["w"]) - max(a["x"], b["x"])
    h = min(a["y"] + a["h"], b["y"] + b["h"]) - max(a["y"], b["y"])
    inter = max(0, w) * max(0, h)
    union = a["w"] * a["h"] + b["w"] * b["h"] - inter
    return inter / union if union else 0.0


def line_cers(pred: list[dict], truth: list[dict]) -> list[float]:
    """One CER per truth line; greedy best-IoU matching, unmatched truth lines score 1.0."""
    pairs = sorted(((iou(p["box"], t["box"]), i, j) for i, p in enumerate(pred) for j, t in enumerate(truth)),
                   reverse=True)
    scores, used_p, used_t = [1.0] * len(truth), set(), set()
    for score, i, j in pairs:
        if score < MIN_IOU:
            break
        if i not in used_p and j not in used_t:
            used_p.add(i)
            used_t.add(j)
            scores[j] = cer(pred[i]["text"], truth[j]["text"])
    return scores


def image_cer(pred: list[dict], truth: list[dict]) -> float:
    s = line_cers(pred, truth)
    return sum(s) / len(s) if s else 0.0


def percentile(xs: list[float], p: float) -> float:
    xs = sorted(xs)
    return xs[max(0, math.ceil(p * len(xs)) - 1)] if xs else 0.0  # nearest-rank


def post_screen(http: httpx.Client, png: Path) -> tuple[list[dict], float]:
    body = {"image_b64": base64.b64encode(png.read_bytes()).decode(), "context": [], "glossary_id": None}
    t0 = time.perf_counter()
    r = http.post("/screen", json=body)
    r.raise_for_status()
    return r.json()["lines"], (time.perf_counter() - t0) * 1000


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--token-env", default="DT_API_TOKEN")
    ap.add_argument("--set", dest="set_name", choices=["synthetic", "real"], required=True)
    ap.add_argument("--out-dir", type=Path, default=ROOT / "eval" / "reports")
    # Gemini's free tier limits requests per minute; the pause is not counted as latency.
    ap.add_argument("--pace", type=float, default=5.0, help="seconds between requests")
    a = ap.parse_args(argv)
    token = os.environ.get(a.token_env)
    if not token:
        sys.exit(f"env {a.token_env} is not set")
    fixtures = ROOT / "tests" / "fixtures" / a.set_name
    if not (fixtures / "truth.json").is_file():
        print(f"no {fixtures / 'truth.json'}: add the {a.set_name} fixture set first", file=sys.stderr)
        return 2
    entries = json.loads((fixtures / "truth.json").read_text(encoding="utf-8"))
    if not entries:
        sys.exit(f"no images in {fixtures / 'truth.json'}")

    failures, lat, per_image, all_lines = [], [], [], []
    http = httpx.Client(base_url=a.url.rstrip("/"), timeout=120, headers={"Authorization": f"Bearer {token}"})
    try:
        cold_ms = post_screen(http, fixtures / entries[0]["file"])[1]
    except Exception as e:
        failures.append(f"warm-up: {type(e).__name__}: {e}")
        cold_ms = float("nan")
    for e in entries:
        time.sleep(a.pace)
        try:
            pred, ms = post_screen(http, fixtures / e["file"])
            lat.append(ms)
        except Exception as ex:
            failures.append(f"{e['file']}: {type(ex).__name__}: {ex}")
            pred = []  # a failed image scores as if nothing was read
        s = line_cers(pred, e["lines"])
        all_lines += s
        per_image.append((sum(s) / len(s) if s else 0.0, e["file"]))

    mean_cer = sum(all_lines) / len(all_lines) if all_lines else 0.0
    p50, p95 = percentile(lat, 0.5), percentile(lat, 0.95)
    ok = mean_cer <= MAX_CER and p95 <= MAX_P95_MS and not failures
    today = datetime.date.today().isoformat()
    worst = sorted(per_image, reverse=True)[:5]
    report = "\n".join([
        f"# Eval {today} - {a.set_name}: {'PASS' if ok else 'FAIL'}",
        "",
        f"- Server host: {urllib.parse.urlsplit(a.url).hostname}",
        f"- Set: {a.set_name}, images: {len(entries)}",
        f"- Mean CER: {mean_cer:.4f} (gate <= {MAX_CER})",
        f"- Latency p50 / p95: {p50:.0f} / {p95:.0f} ms (gate p95 <= {MAX_P95_MS}, warm calls only)",
        f"- Cold start (warm-up call): {cold_ms:.0f} ms",
        f"- Failures: {len(failures)}",
        *[f"  - {f}" for f in failures],
        "",
        "## Worst 5 images by CER",
        "",
        "| image | CER |",
        "|---|---|",
        *[f"| {f} | {c:.4f} |" for c, f in worst],
        "",
    ])
    a.out_dir.mkdir(parents=True, exist_ok=True)
    out = a.out_dir / f"{today}-{a.set_name}.md"
    out.write_text(report, encoding="utf-8")
    print(report)
    print(f"report: {out}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
