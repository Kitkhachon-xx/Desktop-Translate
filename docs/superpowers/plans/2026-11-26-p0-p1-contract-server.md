# P0 + P1: Contract & Server Implementation Plan

> **Update 2026-12-02:** the GPU design in this document (vLLM, Typhoon 2, thai-trocr, L4/T4) was replaced by one Gemini call per screenshot behind a CPU-only Modal gateway; see `README.md`. Kept as history of the original plan.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ship the shared API contract, mock server, synthetic test fixtures, per-folder CI and a Modal-hosted FastAPI server that does OCR and context-aware EN→TH translation on one L4 GPU container, all inside Modal's free tier.

**Architecture:** `shared/dt_contract` holds Pydantic models that are the single source of truth; `shared/openapi.json` is generated from them for the non-Python clients. The server is one Modal app with two functions: a CPU ASGI gateway (FastAPI, auth, routing) and one L4 class `GpuService` holding both `OcrEngine` (RapidOCR DBNet detection on the container's CPU → `openthaigpt/thai-trocr` recognition on the GPU) and the vLLM translator (Typhoon 2 8B, FP8 on load). The gateway calls `GpuService().ocr.remote` and `GpuService().translate.remote`; `/screen` needs the GPU for translation anyway, so sharing the container adds no GPU time (user decision 2026-11-27: greedy CPU OCR measured 10.8 s/img at 2 threads).

**Tech Stack:** Python 3.11 (server, via `uv`), FastAPI, Pydantic v2, Modal, RapidOCR (onnxruntime), transformers (TrOCR), vLLM, pytest, Pillow, GitHub Actions, GitHub Projects.

**Spec:** `docs/plans/2026-11-26-desktop-translate-plan.md`

## Global Constraints

- Modal Starter free tier only: workspace spend limit $30/month, set by the user before the first deploy.
- GPU: `L4` only, `max_containers=1`, `scaledown_window=120` (seconds).
- OCR detection runs on CPU inside the L4 container; thai-trocr recognition runs on that same L4 (user decision 2026-11-27: greedy CPU OCR measured 10.8 s/img at 2 threads). Never start a second GPU container for OCR.
- Translation model: `typhoon-ai/llama3.1-typhoon2-8b-instruct`, vLLM `quantization="fp8"`, weights cached in Modal Volume `dt-models`.
- OCR models: RapidOCR PP-OCR detection (DBNet, ONNX) + `openthaigpt/thai-trocr`.
- Context: up to 10 previous lines per request; glossary per game/series from `shared/glossaries/<id>.json`.
- Auth: every endpoint except `GET /health` needs `Authorization: Bearer <token>`; the token comes from Modal Secret `dt-auth`, env `DT_API_TOKEN`. Never commit tokens.
- **Agents must not run `modal deploy`, `modal run` or anything that uses real Modal compute without asking the user first.** All other tests use fakes and the mock server.
- Every task's tests pass locally before the task is handed off (test-before-delivery).
- Branches: `main ← dev ← feat/*`; PRs target `dev`; `dev → main` only after the T9 eval passes.
- Acceptance: warm latency ≤ 3 s per `/screen` call; OCR CER ≤ 10% (accuracy ≥ 90%) on the eval set.

## Review Focus

1. **Image with no text** → `/ocr` and `/screen` return `lines: []` with HTTP 200, and `/screen` does not call the translator (T8).
2. **LLM output with the wrong number of lines or broken JSON** → translations are never misaligned; fall back to translating line by line (T6 parser + T7 engine).
3. **Oversized image** (decoded > 10 MB) or a non-image payload → HTTP 413 / 422, never a 500, and no OCR call (T8).
4. **Missing or wrong bearer token** → HTTP 401 before any `.remote()` call, so it can't wake a container or burn credit (T8).
5. **Unknown `glossary_id`** → HTTP 404 `"glossary not found: <id>"`, not a silent translation without the glossary (T6 loader + T8 route).

## Kanban & model tiers

GitHub Project **"Desktop-Translate Board"** with columns Todo / In Progress / Review / Done. One issue per task (T1–T9) with labels `area:*` and `model:*`. The implementer moves its issue to *In Progress* at start and to *Review* when the PR opens; the orchestrator moves it to *Done* on merge.

| Task | Branch | Model / effort | Parallel group |
|---|---|---|---|
| T0 Bootstrap + board | `main`, `dev` | orchestrator | — |
| T1 Contract models | `feat/contract` | sonnet | A (sequential) |
| T2 Mock server | `feat/contract` | sonnet | A |
| T3 Synthetic fixtures | `feat/contract` | haiku | A |
| T4 CI per folder | `feat/contract` | haiku | A |
| T5 OCR pipeline | `feat/server-ocr` | opus / high | B (parallel) |
| T6 Prompt, parser, glossary, cache key | `feat/server-translate` | sonnet | B |
| T7 vLLM translator on Modal | `feat/server-translate` | opus / high | B (after T6) |
| T8 Gateway, auth, routes | `feat/server-gateway` | sonnet | C (after T5+T7 merge) |
| T9 Deploy + eval (user-gated) | `dev` | opus / high | D |
| Reviews of every PR | — | opus | — |

If a sonnet task fails review twice, re-dispatch it on opus.

## File structure

```
shared/
  pyproject.toml                 # package dt-contract
  dt_contract/__init__.py
  dt_contract/models.py          # T1 request/response models
  dt_contract/export.py          # T1 writes shared/openapi.json
  openapi.json                   # T1 generated, committed
  glossaries/pgr.json            # T1 sample glossary
  mock/mock_server.py            # T2
  tests/test_models.py           # T1
  tests/test_mock_server.py      # T2
tests/fixtures/
  make_synthetic.py              # T3
  synthetic/*.png + truth.json   # T3 generated, committed
  real/README.md                 # T3 (user drops real images here)
.github/workflows/
  shared.yml  server.yml         # T4
server/
  pyproject.toml                 # T5 creates; T6–T8 add deps
  dt_server/ocr.py               # T5
  dt_server/prompt.py            # T6
  dt_server/glossary.py          # T6
  dt_server/cache.py             # T6
  dt_server/translator.py        # T7
  dt_server/api.py               # T8 FastAPI routes (pure, engines injected)
  dt_server/modal_app.py         # T5/T7/T8 Modal wiring
  tests/test_ocr.py  test_prompt.py  test_glossary.py  test_cache.py
  tests/test_translator.py  test_api.py  test_contract.py
eval/run_eval.py                 # T9
```

---

### Task 0: Bootstrap repo + Kanban board (orchestrator)

**Files:** existing `docs/plans/*`, `docs/superpowers/plans/*`; create `.gitignore` (Python, `.venv`, `__pycache__`, `.env`).

- [ ] **Step 1:** Ask the user to run `! gh auth refresh -s project` (one time).
- [ ] **Step 2:** Commit the docs and `.gitignore` to `main`, push, then create `dev` from `main` and push.
- [ ] **Step 3:** `gh project create --owner Kitkhachon-xx --title "Desktop-Translate Board"`, link it to the repo, and add a Status field with Todo / In Progress / Review / Done.
- [ ] **Step 4:** Create labels `area:contract area:ocr area:translate area:gateway area:eval model:haiku model:sonnet model:opus`. Create issues T1–T9 (title = task name, body = link to this plan section + its branch), add them to the project with Status = Todo.
- [ ] **Step 5:** Verify: `gh project item-list <n> --owner Kitkhachon-xx` lists 9 items.

---

### Task 1: Contract models + OpenAPI export

**Files:** Create `shared/pyproject.toml`, `shared/dt_contract/{__init__,models,export}.py`, `shared/openapi.json`, `shared/glossaries/pgr.json`; Test `shared/tests/test_models.py`

**Interfaces — Produces** (in `dt_contract.models`, all Pydantic v2 `BaseModel`):
- `Box(x: int, y: int, w: int, h: int)` with all values ≥ 0
- `OcrLine(box: Box, text: str, confidence: float)` with confidence in [0, 1]
- `OcrRequest(image_b64: str)`; `OcrResponse(lines: list[OcrLine], elapsed_ms: int)`
- `TranslateRequest(lines: list[str], context: list[str] = [], glossary_id: str | None = None)`, where `lines` has 1–50 items and `context` 0–10
- `TranslateResponse(translations: list[str], cached: list[bool], elapsed_ms: int)`
- `ScreenRequest(image_b64: str, context: list[str] = [], glossary_id: str | None = None)`
- `ScreenResponse(lines: list[OcrLine], translations: list[str], elapsed_ms: int)`
- `Glossary(id: str, name: str, terms: dict[str, str])`
- `dt_contract.export.main()` writes an OpenAPI 3.1 document with these schemas to `shared/openapi.json`
- Glossary file format: `{"id": "pgr", "name": "Punishing: Gray Raven", "terms": {"<English>": "<Thai>"}}`. Put 2–3 placeholder terms in it and a top-level `"_note": "edit terms"` key, which `Glossary` must ignore (`extra="ignore"`).

- [ ] **Step 1: Write failing tests:** `test_translate_request_limits` (51 lines → `ValidationError`; 11 context lines → `ValidationError`; 0 lines → `ValidationError`); `test_confidence_range` (1.5 → error); `test_glossary_file_loads` (`Glossary.model_validate_json(open("shared/glossaries/pgr.json").read()).id == "pgr"`); `test_openapi_up_to_date` (regenerate into memory == committed `shared/openapi.json`).
- [ ] **Step 2:** `cd shared && uv run --python 3.11 pytest -q` → FAIL (import error).
- [ ] **Step 3:** Implement the models, export and glossary per the Interfaces block; run `uv run python -m dt_contract.export`.
- [ ] **Step 4:** `uv run --python 3.11 pytest -q` → all PASS.
- [ ] **Step 5:** Commit `feat(contract): request/response models and openapi export`.

---

### Task 2: Mock server

**Files:** Create `shared/mock/mock_server.py`; Test `shared/tests/test_mock_server.py`

**Interfaces — Consumes:** T1 models. **Produces:** FastAPI `app` with `GET /health`, `POST /ocr`, `POST /translate`, `POST /screen`, using the same auth rule as the real server (token from env `DT_API_TOKEN`, default `"dev-token"`). Canned behaviour: `/ocr` returns one line `"HELLO"` in a box covering the image; `/translate` returns `"[TH] " + line` for each line. Run it with `uv run uvicorn mock.mock_server:app --port 8787`; clients in P2–P4 build against it.

- [ ] **Step 1: Failing tests** (FastAPI `TestClient`): `test_health_no_auth` → 200; `test_translate_requires_token` → 401 without a header; `test_translate_echo` → `translations == ["[TH] Hi"]`, `cached == [False]`; `test_responses_validate` (each response parses with its T1 model).
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run → PASS.
- [ ] **Step 5:** Commit `feat(contract): mock server`.

---

### Task 3: Synthetic OCR fixtures

**Files:** Create `tests/fixtures/make_synthetic.py`, `tests/fixtures/synthetic/` (generated PNGs + `truth.json`), `tests/fixtures/real/README.md`

**Interfaces — Produces:** `truth.json` = `[{"file": "s001.png", "lines": [{"box": {x,y,w,h}, "text": "..."}]}]`, the same shape as `OcrLine` without confidence. Generate 30 images with a fixed seed of 42, using Pillow and the default DejaVu font (bundled with Pillow): 15 "game dialogue" images (dark translucent box at the bottom of a 1280×720 gradient, 1–3 lines of white text) and 15 "manga" images (white ellipse bubbles on a grey screentone 800×1200, 1–4 short uppercase lines each). Text comes from a fixed list of ~60 English sentences in the script. `real/README.md` tells the user to add real screenshots with the same `truth.json` format.

- [ ] **Step 1: Failing test** `tests/fixtures/test_synthetic.py::test_truth_matches_files`: every `truth.json` file exists; every box lies inside its image bounds; the count is 30.
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement the generator, run it, and commit the outputs (size ≤ 10 MB total).
- [ ] **Step 4:** Run → PASS; running the generator twice yields byte-identical `truth.json`.
- [ ] **Step 5:** Commit `test(fixtures): synthetic game/manga OCR fixtures`.

---

### Task 4: CI per folder

**Files:** Create `.github/workflows/shared.yml`, `.github/workflows/server.yml`

Each workflow runs on `pull_request` and `push` to `dev`/`main`, filtered by `paths:` (`shared/**` or `tests/fixtures/**` for shared.yml; `server/**` or `shared/**` for server.yml). Steps: `astral-sh/setup-uv`, `uv run --python 3.11 pytest -q` in the folder. `server.yml` runs only tests not marked `@pytest.mark.modal` (`-m "not modal"`), so CI never touches Modal.

- [ ] **Step 1:** Write the workflows.
- [ ] **Step 2:** Verify locally with `uv run --python 3.11 pytest -q` in `shared/`; validate the YAML with `python -c "import yaml,sys;[yaml.safe_load(open(f)) for f in sys.argv[1:]]" .github/workflows/*.yml`.
- [ ] **Step 3:** Commit, push `feat/contract`, open PR → `dev`; CI green → review → merge.

---

### Task 5: OCR pipeline (opus / high)

**Files:** Create `server/pyproject.toml` (deps: `rapidocr`, `onnxruntime`, `transformers`, `torch` CPU, `pillow`, `dt-contract` as a path dependency on `../shared`), `server/dt_server/ocr.py`, part of `server/dt_server/modal_app.py`; Test `server/tests/test_ocr.py`

**Interfaces — Consumes:** `OcrLine`, `Box` (T1); fixtures + `truth.json` (T3).
**Produces:**
- `detect_lines(img: PIL.Image.Image) -> list[Box]`: RapidOCR detection only (no recognition), boxes sorted top-to-bottom, then left-to-right
- `class OcrEngine: __init__(self) ; run(self, img: PIL.Image.Image) -> list[OcrLine]`: crops each box with 4 px padding and recognises the crops in one batch with thai-trocr (`VisionEncoderDecoderModel` + `TrOCRProcessor`); confidence = mean token probability
- `cer(pred: str, truth: str) -> float` (Levenshtein / len(truth)) in `ocr.py`, reused by T9
- `OcrEngine` runs thai-trocr on CUDA when `torch.cuda.is_available()`, else CPU (so local tests stay CPU). The Modal wiring lives in T7's `GpuService.ocr` (user decision 2026-11-27: greedy CPU OCR measured 10.8 s/img at 2 threads); T5's CPU `OcrService` is removed.

- [ ] **Step 1: Failing tests:** `test_blank_image_returns_empty` (an 800×600 white image → `[]`); `test_detect_boxes_cover_truth` (on 5 synthetic files, every truth box overlaps a detected box with IoU ≥ 0.3); `test_cer_on_synthetic` (mean `cer` over all 30 fixtures ≤ 0.10, marked `@pytest.mark.slow`); `test_cer_basic` (`cer("abc","abd") == 1/3`).
- [ ] **Step 2:** `cd server && uv run --python 3.11 pytest -q` → FAIL.
- [ ] **Step 3:** Implement. If thai-trocr's CER on the synthetic set is > 0.10, **stop and report the measured CER to the orchestrator** instead of swapping the model; the user decides.
- [ ] **Step 4:** Run all tests, including `-m slow`, → PASS; record the measured CER in the PR body.
- [ ] **Step 5:** Commit `feat(server-ocr): DBNet detection + thai-trocr recognition`; push; PR → `dev`.

---

### Task 6: Prompt builder, output parser, glossary loader, cache key

**Files:** Create `server/dt_server/{prompt,glossary,cache}.py`; Tests `server/tests/test_{prompt,glossary,cache}.py`

**Interfaces — Consumes:** `Glossary`, `TranslateRequest` (T1).
**Produces:**
- `build_messages(lines: list[str], context: list[str], glossary: Glossary | None) -> list[dict]`: chat messages for vLLM. The system message (Thai-translator role, keep meaning and tone, natural Thai, use the glossary terms exactly, output JSON only) lists only the glossary terms that appear (case-insensitive) in `lines` + `context`. The user message holds the context as "previous lines" and the numbered `lines`, and asks for `{"t": ["...", ...]}` with exactly `len(lines)` items.
- `parse_output(raw: str, n: int) -> list[str] | None`: extracts the first JSON object, returns `t` if it is a list of `n` strings, else `None`
- `load_glossary(glossary_id: str | None, root: Path) -> Glossary | None`: raises `GlossaryNotFound(glossary_id)` (subclass of `KeyError`) if the file is missing; rejects ids that do not match `^[a-z0-9_-]{1,40}$` (path traversal)
- `cache_key(line: str, glossary_id: str | None, model_rev: str) -> str` = sha256 of those values joined with `\x1f`. One line: `# shortcut: cache ignores context, so a repeated line reuses its first translation; upgrade if it hurts consistency.`

- [ ] **Step 1: Failing tests:**
  - `test_parse_ok` (`'{"t":["ก","ข"]}'`, 2 → `["ก","ข"]`)
  - `test_parse_wrong_count` (→ `None`)
  - `test_parse_garbage` (`"sorry"` → `None`)
  - `test_parse_with_prefix_text` (`'Here: {"t":["ก"]}'`, 1 → `["ก"]`)
  - `test_messages_include_only_used_terms`
  - `test_messages_number_lines`
  - `test_glossary_missing_raises`
  - `test_glossary_rejects_traversal` (`"../x"` → `GlossaryNotFound`)
  - `test_cache_key_stable_and_distinct`
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run → PASS.
- [ ] **Step 5:** Commit `feat(server-translate): prompt, parser, glossary, cache key`.

---

### Task 7: vLLM translator on Modal (opus / high)

**Files:** Create `server/dt_server/translator.py`, add to `server/dt_server/modal_app.py`; Test `server/tests/test_translator.py`

**Interfaces — Consumes:** everything T6 produces.
**Produces:**
- `translate_lines(req: TranslateRequest, generate: Callable[[list[dict]], str], cache: MutableMapping[str, str], glossary_root: Path, model_rev: str) -> TranslateResponse`: looks up the cache per line, sends only the misses in one `generate` call, and on `parse_output → None` retries each missed line on its own (`n=1`). If a single-line retry still fails, it returns the English line unchanged rather than raising. It writes successes back to the cache.
- Modal: `@app.cls(gpu="L4", max_containers=1, scaledown_window=120, volumes={"/models": dt-models}, timeout=600)` class `GpuService` (image: vLLM + the T5 OCR deps + `build-essential` for Triton's C helper; set `HF_HOME=/models/hf`). `@modal.enter()` builds `OcrEngine()` (thai-trocr on CUDA) and loads `vllm.LLM(model="typhoon-ai/llama3.1-typhoon2-8b-instruct", quantization="fp8", download_dir="/models", max_model_len=8192, gpu_memory_utilization=0.80)` (headroom for thai-trocr). `@modal.method() ocr(image_bytes: bytes) -> list[dict]` returns `[l.model_dump() for l in engine.run(Image.open(BytesIO(image_bytes)))]`. `@modal.method() translate(req_json: dict) -> dict` calls `translate_lines` with `generate` = `llm.chat(messages, SamplingParams(temperature=0.2, max_tokens=4096))` and cache = `modal.Dict.from_name("dt-translate-cache", create_if_missing=True)`.

- [ ] **Step 1: Failing tests** (fake `generate` + `dict` cache, no GPU):
  - `test_all_cached_skips_generate` (the fake raises if called)
  - `test_misaligned_output_falls_back_per_line` (the fake returns the wrong count for the batch call, valid output for single calls → correct order)
  - `test_single_line_failure_returns_source`
  - `test_cache_written`
  - `test_modal_smoke`, marked `@pytest.mark.modal` (calls the deployed `GpuService.translate` with 2 PGR-style lines; skipped unless `DT_RUN_MODAL=1`)
- [ ] **Step 2:** Run (`-m "not modal"`) → FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run (`-m "not modal"`) → PASS. **Ask the user** before running `DT_RUN_MODAL=1 uv run pytest -m modal`; record the cold-start and warm latency in the PR body.
- [ ] **Step 5:** Commit `feat(server-translate): vLLM Typhoon2 8B FP8 translator on L4`; PR → `dev`.

---

### Task 8: Gateway, auth, routes

**Files:** Create `server/dt_server/api.py`, finish `server/dt_server/modal_app.py`; Tests `server/tests/test_api.py`, `server/tests/test_contract.py`

**Interfaces — Consumes:** T1 models, `GpuService.ocr` and `GpuService.translate` (T7), `load_glossary` (T6).
**Produces:**
- `make_app(ocr: Callable[[bytes], list[dict]], translate: Callable[[dict], dict], token: str, glossary_root: Path) -> FastAPI`
- Routes: `GET /health` (no auth) → `{"ok": true}`; `POST /ocr`, `POST /translate`, `POST /screen` matching the T1 models
- Validation order on each request: auth (401) → base64 decode (422 on failure) → size > 10 MB (413) → PIL open (422 "not an image") → glossary exists (404) → engine call
- `/screen` = OCR, then translate the line texts if there are any; `lines: []` skips translate
- `modal_app.py`: `@app.function(cpu=1, secrets=[modal.Secret.from_name("dt-auth")]) @modal.asgi_app() def web()` wires `make_app` to `GpuService().ocr.remote` and `GpuService().translate.remote`

- [ ] **Step 1: Failing tests** (fake engines that record calls):
  - `test_health_open`
  - `test_no_token_401_and_no_engine_call`
  - `test_bad_base64_422`
  - `test_oversize_413` (11 MB of bytes)
  - `test_not_image_422`
  - `test_unknown_glossary_404`
  - `test_screen_empty_skips_translate`
  - `test_screen_happy_path`
  - In `test_contract.py`: every route's response validates against the T1 model, and `make_app(...).openapi()` contains the same paths as `shared/openapi.json`
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run → PASS.
- [ ] **Step 5:** Commit `feat(server-gateway): FastAPI gateway with auth and routes`; PR → `dev`.

---

### Task 9: Deploy + eval (user-gated, opus / high)

**Files:** Create `eval/run_eval.py`, `eval/README.md`; output `eval/reports/<date>.md`

**Interfaces — Consumes:** `cer` (T5), the deployed `web` URL, fixtures (T3, plus `real/` if present).
**Produces:** `run_eval.py --url URL --token-env DT_API_TOKEN --set synthetic|real` → calls `/screen` once to warm up (records cold-start time), then once per image. It reports mean CER (box-matched by IoU ≥ 0.3; unmatched truth lines count CER 1.0), latency p50/p95, and the count of failures, writes the markdown report, and exits non-zero if CER > 0.10 or p95 > 3000 ms.

- [ ] **Step 1: Failing test** `eval/test_run_eval.py` against the T2 mock server (started in a fixture): the report is written and the exit code ≠ 0 (mock text "HELLO" gives a high CER). This proves the gate works.
- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** Run → PASS.
- [ ] **Step 5: Ask the user** to confirm the Modal spend limit is set and to create the secret (`! modal secret create dt-auth DT_API_TOKEN=<their token>`). Then, with approval, run `cd server && uv run modal deploy -m dt_server.modal_app` (module mode, with `UV_PROJECT_ENVIRONMENT` set) and `run_eval.py --set synthetic`.
- [ ] **Step 6:** Commit the report. If it passes, open PR `dev → main` for the user to merge. If it fails, post the numbers and stop.

---

## Self-review notes

- Spec coverage: the contract, mock, fixtures, CI, OCR (detection CPU, recognition L4), translator (L4 FP8), context + glossary, cache, auth, budget guards, eval metrics and Kanban each map to a task. The Modal spend limit is a user action (T9 step 5). Clients (P2–P4) are out of scope for this plan.
- Types: `OcrLine`, `Box`, `TranslateRequest/Response`, `Glossary`, `cer`, `load_glossary`, `GlossaryNotFound` and `translate_lines` use the same names in every task.
