# Desktop-Translate — Plan (2026-11-26)

> **Update 2026-12-02:** the GPU design in this document (vLLM, Typhoon 2, thai-trocr, L4/T4) was replaced by one Gemini call per screenshot behind a CPU-only Modal gateway; see `README.md`. Kept as history of the original plan.

## Summary
A cross-platform tool that translates English text on screen into Thai while keeping context and meaning, for game story dialogue (e.g. PGR) and English manga read online. Clients (PC, Chrome extension, Android) capture a screen region and send it to one FastAPI service on Modal that does OCR + context-aware translation, then draw the Thai text as an overlay over the original. Everything must run inside Modal's free tier.

## Requirements
- **Must have**
  - Hotkey/button → select region → Thai overlay drawn over the original text positions
  - English → Thai translation that keeps context (previous lines) and consistent names (glossary per game/series)
  - PC (Windows) client for games like PGR
  - Chrome extension for English manga in the browser
  - Android client with overlay on top of other apps (games)
  - Stay within Modal Starter free tier ($30/month credits)
- **Nice to have**
  - Automatic mode (translate when text changes)
  - Usage counter in the app
  - Style profiles per source
- **Non-goals**
  - iOS overlay (platform does not allow it)
  - Public release, user accounts, payments
  - Paid LLM APIs
- **Constraints**
  - One developer + AI agents working in parallel
  - No deadline; minimise cost (free tier only)

## Decisions
| Topic | Decision | Why / alternatives rejected |
|---|---|---|
| Display | Overlay over original text (box fill) | Best reading flow; separate window rejected for manga |
| Trigger | Hotkey / button on selected region | Saves GPU credit; auto mode is later |
| Backend | FastAPI on Modal | User choice; one backend for all clients |
| Text detection | PaddleOCR detection (DBNet), run via RapidOCR ONNX | thai-trocr reads one line only; needs boxes per line/bubble |
| OCR recognition | `openthaigpt/thai-trocr` (103M, th+en, Apache-2.0) — v1.0 | User choice; re-evaluate after real use |
| OCR compute | Detection on CPU, thai-trocr on the **same L4 container** as the translator | Changed 2026-11-27: greedy CPU OCR measured 10.8 s/img (target 3 s); `/screen` wakes the GPU for translation anyway |
| Translator | `typhoon-ai/llama3.1-typhoon2-8b-instruct`, FP8 quantized on load by vLLM, on **L4** | Thai-focused; no ready AWQ build exists (checked 2026-11-26), L4 supports FP8 natively; L4 ~$0.80/h ≈ 35 GPU-h/month in budget |
| Context | Previous 5–10 lines + glossary per game/series | Keeps pronouns, tone and names consistent |
| Budget guard | `scaledown_window` 2 min, Modal workspace spend limit $30, translation cache (Modal Dict/Volume), `max_containers=1` | Never exceed free tier |
| PC client | Python + PySide6 | Good OCR/overlay ecosystem, quick to build |
| Mobile | Kotlin Android (overlay + MediaProjection) + Chrome extension | Native is the direct path for overlays; Flutter rejected |
| Repo | Monorepo, one `feat/*` branch per module, git worktrees for agents | Parallel work; contract in `shared/` merged first |
| Testing | Unit tests + mock server from contract; GitHub Actions per folder (paths filter); 50-image eval set run manually before merging to `main` | Branches testable in isolation without spending Modal credit |

### Repo layout
```
Desktop-Translate/
├─ shared/         # API contract (OpenAPI / JSON schema), glossaries
├─ server/         # FastAPI on Modal: gateway (CPU) -> GpuService (L4: OCR + translate)
├─ desktop/        # PySide6 hotkey + overlay
├─ extension/      # Chrome extension for manga
├─ android/        # Kotlin overlay + MediaProjection
└─ tests/fixtures/ # PGR / manga images + expected text
```

### Branches
```
main  ← dev ← feat/contract          (merge first)
             ← feat/server-ocr
             ← feat/server-translate
             ← feat/desktop-overlay
             ← feat/extension
             ← feat/android
```

## Approach & phases
1. **P0: Contract & fixtures.** Write the `shared/` OpenAPI schema (`/ocr` → boxes + text, `/translate` → text with context + glossary), a mock server, 30 synthetic eval images with ground truth (real screenshots added later by the user), GitHub Actions per folder and the repo layout. Output: `feat/contract` merged to `dev`.
2. **P1: Server.** `feat/server-ocr` (DBNet det via RapidOCR + thai-trocr; recognition moved to the L4 on 2026-11-27) and `feat/server-translate` (Typhoon 2 8B FP8 on vLLM, L4, cache, glossary) run in parallel, then `feat/server-gateway` (FastAPI, auth). Output: deployed Modal app + eval report. Task-level plan: `docs/superpowers/plans/2026-11-26-p0-p1-contract-server.md`.
3. **P2: PC client.** `feat/desktop-overlay`: PySide6 region select, hotkey, overlay rendering, built against the mock first and then the real server. Output: Windows app working on PGR.
4. **P3: Chrome extension.** `feat/extension`: capture the visible tab or image and draw an overlay on manga pages. Output: unpacked extension.
5. **P4: Android.** `feat/android`: MediaProjection capture, floating button, overlay window. Output: debug APK.

Clients can start in parallel against the mock as soon as P0 merges.

## Expected results
- **Deliverables:** Modal app (server), Windows PySide6 app, Chrome extension, Android APK, eval report
- **Success metrics:**
  - Latency ≤ 3 s per screen (warm GPU, hotkey → overlay)
  - OCR accuracy ≥ 90% (character-level, CER ≤ 10%) on the 50-image eval set
  - Modal spend ≤ $30 per month
- **Acceptance checks:** the eval set passes the metrics above before each merge to `main`; each module's CI is green; a manual demo on a PGR dialogue scene and one manga chapter

## Risks & open questions
- **thai-trocr on stylised manga / game fonts.** It is untested. Mitigation: measure on the eval set in P1; the user reports back after real use and the model can be swapped.
- **Cold start ~30–60 s** on the first request of a session. Expect longer (~45–90 s) because FP8-on-load reads ~16 GB of BF16 weights. Mitigation: weights cached in a Modal Volume, 2-min scaledown window, show a "warming up" state in the clients.
- **Typhoon 2 8B AWQ availability.** Resolved: no AWQ build exists; use FP8 on load (decided 2026-11-26).
- **Free-tier figure.** Most sources say $30/month; one says $5. Mitigation: confirm on the live modal.com/pricing page and set the spend limit before the first deploy.
- **Public endpoint draining credit.** Mitigation: auth token, `max_containers=1`, spend limit.
- **Detection misses on manga bubbles or vertical text.** Mitigation: eval set covers these cases; fallback is to OCR the whole selected region.
- **Android overlay permissions** (SYSTEM_ALERT_WINDOW, MediaProjection consent every session). Mitigation: handle them in P4 UX.

## Assumptions (mine, not confirmed)
- The overlay hides the original text with a plain filled box (no inpainting) in v1.0.
- The endpoint is protected by a simple bearer token stored in each client's settings.
- Desktop target is Windows only for v1.0.
- Context window is the last 5–10 lines per session/profile, held client-side and sent with each request.

## Execution model
- Work is split into sub-agent tasks, one `feat/*` branch per module; each task is test-first and its tests must pass before the PR opens; an Opus reviewer checks every PR before it merges into `dev`.
- Model tiers: Haiku for scaffolding/CI, Sonnet for standard modules, Opus (high effort) for the OCR pipeline, the vLLM translator, eval and reviews. A Sonnet task that fails review twice is re-dispatched on Opus.
- Progress is tracked on the GitHub Project "Desktop-Translate Board" (Todo / In Progress / Review / Done), one issue per task.
- Anything that spends real Modal compute (`modal deploy`, `modal run`, GPU eval) needs the user's approval first.
- Agent working rules live in `AGENTS.md`.

## Next steps
- User: run `gh auth refresh -s project` so the board can be created.
- User: confirm the Modal free-tier amount, set a $30 workspace spend limit, create Modal Secret `dt-auth`.
- Orchestrator: create the board + issues T1–T9, then dispatch group A (`feat/contract`).
- User (later): add real PGR/manga screenshots to `tests/fixtures/real/` for the final eval.
