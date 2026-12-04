# Desktop-Translate

Translates English text on your screen into Thai and keeps the story context. Made for game dialogue (e.g. *Punishing: Gray Raven*) and English manga read online: press a hotkey, drag a frame around the text, and the Thai translation is drawn over the original.

> **Status:** the server and the Windows PC app work end to end. Eval on the deployed server (30 synthetic images): CER 0.000, warm p95 2.35 s, no failures. Not yet tried: real game/manga screenshots, Chrome extension, Android app.

## Quick start (Windows)

**What you need:** Windows 10/11, a free [Google AI Studio](https://aistudio.google.com/apikey) account and a free [Modal](https://modal.com) account (the server runs on Modal's free credit, translation runs on Google's free tier). There is no installer yet: you run it from source with one command.

> **Already have a server URL and token from someone running one?** Do step 1, 2 and 5 only (skip 3 and 4).

1. **Install the tools** (PowerShell):
   ```powershell
   winget install --id Git.Git
   winget install --id astral-sh.uv
   ```
   Open a new PowerShell window afterwards.
2. **Get the code.** The repository is currently private: ask the owner to add you (git will then ask you to sign in to GitHub), or ask for a zip and unpack it.
   ```powershell
   git clone https://github.com/Kitkhachon-xx/Desktop-Translate.git
   cd Desktop-Translate
   ```
3. **Create your own server** (once, about 5 minutes):
   1. In the Modal dashboard set a **usage limit of $30** (Settings → Usage & billing).
   2. Create a Gemini API key at <https://aistudio.google.com/apikey>.
   3. Log in and create the two secrets (choose any long random text as the token):
      ```powershell
      cd server
      uv run modal setup
      uv run modal secret create dt-auth DT_API_TOKEN=<any long random token>
      uv run modal secret create gemini GEMINI_API_KEY=<your Gemini key>
      ```
   4. Deploy it (use this exact form; deploying the file path breaks the container imports):
      ```powershell
      uv run modal deploy -m dt_server.modal_app
      cd ..
      ```
      The last lines print your server URL, like `https://<name>--desktop-translate-web.us-east.modal.run`.
4. **Save the URL and token** where the launcher looks for them (never put them in the repo):
   ```powershell
   mkdir $HOME\.dt-translate -Force
   Set-Content -NoNewline $HOME\.dt-translate\url   "https://<your-modal-url>"
   Set-Content -NoNewline $HOME\.dt-translate\token "<the same token>"
   ```
5. **Run it**, from the repo folder (or double-click `run.cmd`):
   ```powershell
   .\run.cmd
   ```
   The first run installs the Python environment (a few minutes); later runs start in seconds. A small icon appears in the system tray.

## Using it

| Key | What it does |
|---|---|
| **Ctrl+Alt+T** | Drag a frame around the text, then it is translated. Every press opens a new frame. |
| **Ctrl+Alt+R** | Translate the last frame again, without dragging (e.g. the next line in the same dialogue box). |
| **Esc** | Hide the translation (only while it is showing, so your game keeps its own Esc). |

Right-click the tray icon to choose a region or quit.

**Tips**
- Run the game in **borderless or windowed** mode. Exclusive fullscreen hides the overlay.
- Drag the frame **tightly around the text box** you want (a dialogue box, one speech bubble, a page of captions). A smaller frame is faster and more accurate.
- For game dialogue, crop the dialogue box once with **Ctrl+Alt+T**, then press **Ctrl+Alt+R** for each new line.
- The last 10 lines are always sent as context (across crops too), so names and tone stay consistent. Restart the app to start a fresh story.
- Names and terms: add them to a glossary (see below) so they are always translated the same way.

## When the free Gemini quota runs out (Plan B)

The app switches on its own; nothing to configure.

1. Every press asks Gemini first.
2. If Gemini answers "quota used up" (HTTP 429), the app reads the text itself with **Windows OCR** (offline, English) and sends only the lines to the backup model, **typhoon-translate 1.5 (4B)**, which runs on a Modal T4 GPU.
3. The tray shows "Gemini quota used up: using the backup model" once.
4. The first backup translation after the GPU has been idle for 2 minutes takes about **1-2 minutes** (the model loads); after that about **2 s** per press.
5. As soon as Gemini has quota again, the next press uses Gemini.

The backup model spends Modal credit only while it runs (about $0.6/hour, off after 2 idle minutes). Windows OCR reads plain game fonts well; stylised manga lettering reads worse than with Gemini.

## Troubleshooting

| Symptom | Fix |
|---|---|
| "Missing DT_API_URL / DT_API_TOKEN" when starting | Do step 4: both files must exist in `%USERPROFILE%\.dt-translate\`. |
| Tray message "Invalid API token" | The token in `~\.dt-translate\token` must equal the `DT_API_TOKEN` you put in the `dt-auth` secret. After changing the secret, run `modal deploy` again. |
| "Cannot reach server" | Check the URL in `~\.dt-translate\url` and your internet connection; open `<url>/health` in a browser, it should show `{"ok":true}`. |
| "Free translation quota used up" | Gemini's free tier limits requests per minute and per day. Wait a minute and press the hotkey again. |
| "Ctrl+Alt+T is already used by another app" | Another copy is running or another program owns the key. `run.cmd` closes old copies; otherwise close the other program. |
| Nothing appears over the game | Switch the game to borderless/windowed. |
| Some lines are missing or wrong | Drag a tighter frame around just the text; make sure the text is not covered by effects. |
| First press after a long pause is slower | The small server container wakes up (a few seconds). In Plan B the backup GPU also has to load (1-2 minutes). |
| "Windows OCR failed" in Plan B | Install the English language (Settings → Time & language → Language & region → Add a language → English) with its OCR feature. |
| "the backup model failed" | The Plan B server part is not deployed or out of credit; redeploy (step 3) and check the Modal usage limit. |

## Limits and privacy

- **Windows only** for now. The Chrome extension (manga) and the Android app are planned, not built.
- **English → Thai only.** Quality depends on the Gemini model; stylised fonts and very small text read worse.
- **Free-tier limits.** Requests per minute/day are capped by Google; when they run out the app uses Plan B (above). Speed varies: about 2 s typically, sometimes 3 s or more.
- **Privacy.** Each screenshot of the frame you select is sent to your Modal server and then to Google's Gemini API (in Plan B only the recognised text goes to your own Modal GPU). On the free tier Google may use what you send to improve its models, so do not translate anything private. Only the region you select is captured, and only when you press the hotkey.
- **Your own server.** The URL and token are private to you. Keep the token secret: anyone with both can spend your Gemini quota.

## Glossaries

Name and term lists per game or series live in `shared/glossaries/<id>.json`:

```json
{ "id": "pgr", "name": "Punishing: Gray Raven", "terms": { "Lucia": "ลูเซีย" } }
```

Add a file for a new game or manga series, deploy again (the glossaries ship with the server), and start the app with that id:

```powershell
$env:DT_GLOSSARY = "<id>"; .\run.cmd
```

The default is `pgr`.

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

Plan B (Gemini answered 429):
Client: Windows OCR → lines + boxes ──► POST /translate ──► TyphoonService (Modal T4, vLLM,
                                                           typhoon-translate1.5-4b, fp16)
```

No GPU: the gateway is a small CPU function (starts in seconds, fits Modal's free $30/month), and Gemini runs on Google's free tier. When the free tier runs out the server answers 429 and the PC app shows "quota used up".

---

## For developers

### Platforms and phases

| Phase | Part | Folder | State |
|---|---|---|---|
| P0 | API contract, mock server, test fixtures, CI | `shared/`, `tests/fixtures/` | done |
| P1 | Server: Gemini OCR + translation behind a Modal gateway | `server/` | done |
| P2 | PC app (Windows, PySide6) | `desktop/` | done |
| P3 | Chrome extension for manga | `extension/` | planned |
| P4 | Android app (Kotlin overlay) | `android/` | planned |

Branch flow: `feat/*` → `dev` → `main`. Progress lives on the GitHub Project **Desktop-Translate Board**.

### Documents

- Product plan and decisions (the GPU-era parts are superseded): [`docs/plans/2026-11-26-desktop-translate-plan.md`](docs/plans/2026-11-26-desktop-translate-plan.md)
- Task-level plan for P0 + P1: [`docs/superpowers/plans/2026-11-26-p0-p1-contract-server.md`](docs/superpowers/plans/2026-11-26-p0-p1-contract-server.md)
- Rules for AI agents working in this repo: [`AGENTS.md`](AGENTS.md)

### Tests and the mock server

Requires Python 3.11 via [`uv`](https://docs.astral.sh/uv/).

```bash
# tests, one module at a time
cd shared  && uv run --python 3.11 pytest -q
cd server  && uv run --python 3.11 pytest -q
cd desktop && uv run --python 3.11 pytest -q
uv run --project server pytest -q eval

# mock server for client development (no Modal credit, no Gemini quota)
cd shared && uv run uvicorn mock.mock_server:app --port 8787
```

Run the PC app against the mock: `$env:DT_API_URL="http://127.0.0.1:8787"; $env:DT_API_TOKEN="dev-token"; .\run.cmd`.

If your checkout lives in OneDrive, set `UV_PROJECT_ENVIRONMENT` to a folder outside it (OneDrive locks `.venv` files); `run.cmd` already does this for the PC app.

### Check a deployed server

```powershell
cd server
$env:DT_API_TOKEN = Get-Content $HOME\.dt-translate\token
uv run python ../eval/run_eval.py --url <modal-url> --token-env DT_API_TOKEN --set synthetic
```

The eval sends the 30 synthetic images (`tests/fixtures/synthetic/`) and gates on mean CER ≤ 0.10 and warm p95 ≤ 3 s. It pauses between requests (`--pace`) to stay inside Gemini's per-minute limit.
