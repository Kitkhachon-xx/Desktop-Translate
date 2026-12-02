# Desktop-Translate

Translates English text on screen into Thai and keeps the context, for game story dialogue (e.g. *Punishing: Gray Raven*) and English manga read online. Press a hotkey, select a region, and the Thai translation is drawn over the original text.

> **Status:** server and Windows PC app work end to end. Eval 2026-12-02 on the deployed server (30 synthetic images): CER 0.000, warm p95 2.35 s, no failures. Not yet tried: real game/manga screenshots, Chrome extension, Android app.

## How it works

```
Client (PC / Chrome ext / Android)
  │  screenshot of the selected region
  ▼
Modal gateway (FastAPI, 1 CPU, bearer token; checks size, image, glossary)
  └─► Gemini Flash (Google AI Studio free tier), one call per screenshot:
        reads the English lines + boxes and translates them,
        using the previous lines + glossary as context
  ▼
Thai lines + boxes → client draws the overlay
```

No GPU: the gateway is a small CPU function (starts in seconds, fits Modal's free $30/month), and Gemini runs on Google's free tier. The free tier is rate-limited per minute and per day; when it runs out the server answers 429 and the PC app shows "quota used up". On the free tier Google may use what you send to improve its models.

## Platforms and phases

| Phase | Part | Folder | Branch |
|---|---|---|---|
| P0 | API contract, mock server, test fixtures, CI | `shared/`, `tests/fixtures/` | `feat/contract` |
| P1 | Server: Gemini OCR + translation behind a Modal gateway | `server/` | `feat/gemini` |
| P2 | PC app (Windows, PySide6) | `desktop/` | `feat/desktop-overlay` |
| P3 | Chrome extension for manga | `extension/` | `feat/extension` |
| P4 | Android app (Kotlin overlay) | `android/` | `feat/android` |

Branch flow: `feat/*` → `dev` → `main`. Progress lives on the GitHub Project **Desktop-Translate Board**.

## Documents

- Product plan and decisions: [`docs/plans/2026-11-26-desktop-translate-plan.md`](docs/plans/2026-11-26-desktop-translate-plan.md)
- Task-level plan for P0 + P1: [`docs/superpowers/plans/2026-11-26-p0-p1-contract-server.md`](docs/superpowers/plans/2026-11-26-p0-p1-contract-server.md)
- Rules for AI agents working in this repo: [`AGENTS.md`](AGENTS.md)

## Setup

Requirements: Python 3.11 via [`uv`](https://docs.astral.sh/uv/), a Modal account, a Google AI Studio API key.

```bash
# run the tests for one module
cd shared && uv run --python 3.11 pytest -q

# run the mock server for client development (no Modal credit used)
cd shared && uv run uvicorn mock.mock_server:app --port 8787
```

### Run the PC app (Windows)

One time: save the server URL and API token (never commit them) in `~\.dt-translate\`:

```powershell
mkdir $HOME\.dt-translate -Force
Set-Content -NoNewline $HOME\.dt-translate\url   "https://<your-modal-url>"
Set-Content -NoNewline $HOME\.dt-translate\token "<your DT_API_TOKEN>"
```

Then, every time, from the repo root (or just double-click `run.cmd`):

```powershell
.\run.cmd
```

It creates the virtualenv on the first run (outside OneDrive), stops any old instance so the hotkeys are free, and starts the tray app. For development without the real server, run the mock (`cd shared; uv run uvicorn mock.mock_server:app --port 8787`) and set `$env:DT_API_URL="http://127.0.0.1:8787"; $env:DT_API_TOKEN="dev-token"` before `.\run.cmd`.

- **Ctrl+Alt+T**: translate the remembered region (asks for a region the first time).
- **Ctrl+Alt+R**: select a new region (also resets the dialogue context).
- **Esc**: hide the overlay. Right-click the tray icon to select a region or quit.
- Run the game in **borderless or windowed** mode; exclusive fullscreen hides the overlay.

### Deploy the server (owner only)

1. Set a **$30 usage limit** in the Modal dashboard.
2. Create an API key at <https://aistudio.google.com/apikey>.
3. Create the Modal secrets (PowerShell, in `server/`):
   ```powershell
   uv run modal secret create dt-auth DT_API_TOKEN=<any long random token>
   uv run modal secret create gemini GEMINI_API_KEY=<AI Studio key>
   ```
4. Deploy in module mode (deploying the file path breaks the container imports):
   ```powershell
   uv run modal deploy -m dt_server.modal_app
   ```
5. Check it: `uv run python ../eval/run_eval.py --url <modal-url> --token-env DT_API_TOKEN --set synthetic`

## Glossaries

Name and term lists per game/series live in `shared/glossaries/<id>.json`:

```json
{ "id": "pgr", "name": "Punishing: Gray Raven", "terms": { "Lucia": "ลูเซีย" } }
```

Add a file to support a new game or manga series, then pass its `glossary_id` from the client.
