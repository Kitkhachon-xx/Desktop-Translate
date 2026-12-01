# Desktop-Translate

Translates English text on screen into Thai and keeps the context, for game story dialogue (e.g. *Punishing: Gray Raven*) and English manga read online. Press a hotkey, select a region, and the Thai translation is drawn over the original text.

> **Status:** server deployed on Modal (T4, Typhoon 2 3B) and the Windows PC app works against it. Eval 2026-12-01: CER 0.098 (pass), warm p95 5.5 s (target 3 s, not met yet).

## How it works

```
Client (PC / Chrome ext / Android)
  │  screenshot of the selected region
  ▼
Modal gateway (FastAPI, CPU, bearer token)
  └─► GpuService (T4, one container)
        ├─ ocr:       DBNet detection (CPU) → thai-trocr recognition (GPU)
        └─ translate: Typhoon 2 3B (fp16, vLLM) + previous lines + glossary
  ▼
Thai lines + boxes → client draws the overlay
```

Everything runs inside Modal's **free tier** ($30/month credit): the GPU scales to zero after 2 idle minutes, only one GPU container is allowed, and repeated lines come from a cache.

## Platforms and phases

| Phase | Part | Folder | Branch |
|---|---|---|---|
| P0 | API contract, mock server, test fixtures, CI | `shared/`, `tests/fixtures/` | `feat/contract` |
| P1 | Server: OCR + translation on Modal | `server/` | `feat/server-ocr`, `feat/server-translate`, `feat/server-gateway` |
| P2 | PC app (Windows, PySide6) | `desktop/` | `feat/desktop-overlay` |
| P3 | Chrome extension for manga | `extension/` | `feat/extension` |
| P4 | Android app (Kotlin overlay) | `android/` | `feat/android` |

Branch flow: `feat/*` → `dev` → `main`. Progress lives on the GitHub Project **Desktop-Translate Board**.

## Documents

- Product plan and decisions: [`docs/plans/2026-11-26-desktop-translate-plan.md`](docs/plans/2026-11-26-desktop-translate-plan.md)
- Task-level plan for P0 + P1: [`docs/superpowers/plans/2026-11-26-p0-p1-contract-server.md`](docs/superpowers/plans/2026-11-26-p0-p1-contract-server.md)
- Rules for AI agents working in this repo: [`AGENTS.md`](AGENTS.md)

## Setup (once P0/P1 land)

Requirements: Python 3.11 via [`uv`](https://docs.astral.sh/uv/), a Modal account.

```bash
# run the tests for one module
cd shared && uv run --python 3.11 pytest -q

# run the mock server for client development (no Modal credit used)
cd shared && uv run uvicorn mock.mock_server:app --port 8787
```

### Run the PC app (Windows)

```powershell
# terminal 1: the mock server (or skip it and point the app at the real server below)
cd shared; uv run uvicorn mock.mock_server:app --port 8787

# terminal 2: the tray app (defaults: http://127.0.0.1:8787, token dev-token, glossary pgr)
cd desktop
# $env:DT_API_URL="https://<your-modal-url>"; $env:DT_API_TOKEN="<your token>"; $env:DT_GLOSSARY="pgr"
uv run python -m dt_desktop
```

- **Ctrl+Alt+T**: translate the remembered region (asks for a region the first time).
- **Ctrl+Alt+R**: select a new region (also resets the dialogue context).
- **Esc**: hide the overlay. Right-click the tray icon to select a region or quit.
- Run the game in **borderless or windowed** mode; exclusive fullscreen hides the overlay.
- The first call after the server idles can take up to a minute (GPU cold start).

Before the first deploy (owner only):
1. Set a **$30 workspace spend limit** in the Modal dashboard.
2. `modal secret create dt-auth DT_API_TOKEN=<your token>`
3. `cd server && UV_PROJECT_ENVIRONMENT=<venv outside OneDrive> uv run modal deploy -m dt_server.modal_app` (module mode; deploying the file path breaks the container imports)

## Glossaries

Name and term lists per game/series live in `shared/glossaries/<id>.json`:

```json
{ "id": "pgr", "name": "Punishing: Gray Raven", "terms": { "Lucia": "ลูเซีย" } }
```

Add a file to support a new game or manga series, then pass its `glossary_id` from the client.
