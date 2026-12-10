# P3 Chrome Extension Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** An unpacked Chrome extension (Manifest V3) that lets the user drag a frame on any web page (manga readers included), sends that crop to the existing `/screen` endpoint and draws the Thai translation over the original text.

**Architecture:** Plain ES modules with no bundler or build step. A content script draws the drag frame and the result overlay. The service worker captures the tab (`chrome.tabs.captureVisibleTab`), crops it with `OffscreenCanvas`, calls the server and sends the result back. The logic that can be tested (API client, context, geometry, orchestration) lives in pure modules with injected dependencies and is tested with `node --test`. The server and the contract do not change.

**Tech Stack:** Chrome MV3, vanilla JavaScript (ES2022 modules), Node 24 `node:test` + `node:assert` (no npm dependencies).

**Spec:** `docs/plans/2026-11-26-desktop-translate-plan.md` (P3 line + Decisions), plus the decisions from 2026-12-11: use a drag frame like the PC app (no click-an-image mode), and **no Plan B in the extension**: a 429 only shows a message.

## Global Constraints

- Contract: request/response shapes are `ScreenRequest` / `ScreenResponse` in `shared/dt_contract/models.py`. Field names are exactly `image_b64`, `context`, `glossary_id`, `lines[].box{x,y,w,h}`, `lines[].text`, `translations`, `elapsed_ms`. Do not change the contract.
- `context` holds at most **10** English lines (the server returns 422 above 10). The client deduplicates them the same way as `desktop/dt_desktop/client.py`.
- Auth header: `Authorization: Bearer <token>`. The token and URL are kept only in `chrome.storage.local` and never go into the repo.
- Images are capped at **10 MB** (the server returns 413). Send PNG.
- Error messages use the same wording as `HINTS` in `desktop/dt_desktop/client.py` (401/404/413/422/429).
- No Plan B: on a 429 show "Free translation quota used up, wait a minute and try again" and do not call `/translate` or `/warm`.
- Tests and manual checks use the mock server (`cd shared && uv run uvicorn mock.mock_server:app --port 8787`, token `dev-token`). Calls to the real server are made only after the user approves (AGENTS.md).
- Branch `feat/extension`, PR into `dev`, Conventional Commits. Test command: `cd extension && node --test`.
- Shortcuts: `Alt+Shift+T` = drag a new frame, `Alt+Shift+R` = translate the last frame again (the user can change them at `chrome://extensions/shortcuts`).

## Review Focus

1. **The previous overlay gets captured again:** `Alt+Shift+R` while a Thai overlay is still showing → it must be removed **before** `captureVisibleTab`, otherwise Gemini reads the Thai text instead of the English. Test in Task 3 (`hides overlay before capture`).
2. **Page zoom / HiDPI:** at 125% zoom or on a high-DPI screen, the capture is not the same size as the CSS pixels → compute `scale = bitmap.width / viewportWidth` from the real image, not from `devicePixelRatio`. Test in Task 2 (`scale from bitmap`).
3. **Pages where content scripts cannot run** (`chrome://`, the Chrome Web Store, the built-in PDF viewer) → show the message "This page cannot be translated" on the badge/notification instead of failing silently. Test in Task 3 (`restricted page`).
4. **The page scrolls after translating** (long-strip manga) → the overlay must stay on its bubble: use `position:absolute` plus the scroll offset at capture time, not `position:fixed`. Test in Task 2 (`boxToPage adds scroll`).
5. **The service worker is killed after 30 s idle** → context and the last frame are lost. Store them in `chrome.storage.session` keyed by `tabId`. Test in Task 3 (`context survives worker restart`).

---

### Task 1: API client and context

**Files:**
- Create: `extension/package.json` (`{"type":"module","private":true,"scripts":{"test":"node --test"}}`)
- Create: `extension/src/api.js`
- Test: `extension/tests/api.test.js`

**Interfaces:**
- Produces:
  - `class ApiError extends Error`, `class QuotaExceeded extends ApiError`
  - `export const HINTS: Record<number,string>`: the same text as the desktop client
  - `export async function screen(cfg: {fetch, baseUrl: string, token: string, glossaryId: string|null}, pngB64: string, context: string[]): Promise<ScreenResponse>`
  - `export function nextContext(context: string[], resp: ScreenResponse): string[]`: append `resp.lines[].text`, skip lines already present, keep the last 10

- [ ] **Step 1: Write the failing tests** (fake `fetch` returning `new Response(...)`)
  - `posts screen request`: URL `${baseUrl}/screen`, method POST, header `Authorization: Bearer t`, body `{image_b64:"AAA", context:["a"], glossary_id:null}`
  - `returns parsed response` on 200
  - `401 throws ApiError with hint`: message contains `Invalid API token` and `[401]`
  - `429 throws QuotaExceeded` (`instanceof QuotaExceeded`), message equals `HINTS[429]`
  - `network error throws ApiError "Cannot reach server"` (fake fetch rejects with `TypeError`)
  - `nextContext dedupes and caps at 10`: 8 old lines plus 4 new lines, one of them a duplicate → length 10, the last element is the newest line, no duplicates
- [ ] **Step 2:** `cd extension && node --test` → FAIL (module not found)
- [ ] **Step 3: Implement `extension/src/api.js`.** Add a 30 s timeout with `AbortSignal.timeout(30000)` and map `TimeoutError` → `ApiError("Server timed out (try again)")`.
- [ ] **Step 4:** `node --test` → PASS
- [ ] **Step 5: Commit** `feat(extension): screen API client and context`

### Task 2: Geometry (selection frame → crop → overlay)

**Files:**
- Create: `extension/src/geometry.js`
- Test: `extension/tests/geometry.test.js`

**Interfaces:**
- Produces:
  - `export function cropRect(sel: {x,y,w,h} /*CSS px, viewport*/, scale: number): {sx,sy,sw,sh}` (integers, clamped to ≥ 0)
  - `export function scaleOf(bitmapWidth: number, viewportWidth: number): number`
  - `export function boxToPage(box: {x,y,w,h} /*crop px*/, sel, scroll: {x,y}, scale): {left,top,width,height}` (CSS px, page coordinates)

- [ ] **Step 1: Write the failing tests**
  - `scale from bitmap`: `scaleOf(2400, 1920) === 1.25`
  - `cropRect scales and rounds`: `cropRect({x:10,y:20,w:100,h:50}, 1.25)` → `{sx:12,sy:25,sw:126,sh:63}` (floor the start, ceil the end: 12.5→12, 137.5→138)
  - `boxToPage adds scroll`: `boxToPage({x:125,y:0,w:125,h:25}, {x:10,y:20,w:300,h:100}, {x:0,y:500}, 1.25)` → `{left:110,top:520,width:100,height:20}`
  - `tiny selection rejected`: `cropRect` with w or h < 8 CSS px throws `RangeError` (prevents accidental clicks)
- [ ] **Step 2:** `node --test` → FAIL
- [ ] **Step 3: Implement `extension/src/geometry.js`**
- [ ] **Step 4:** `node --test` → PASS
- [ ] **Step 5: Commit** `feat(extension): selection/crop/overlay geometry`

### Task 3: Service worker, content script, options, manifest

**Files:**
- Create: `extension/manifest.json`, `extension/src/background.js`, `extension/src/flow.js`, `extension/src/content.js`, `extension/src/content.css`, `extension/options.html`, `extension/src/options.js`, `extension/icons/128.png`
- Test: `extension/tests/flow.test.js`

**Interfaces:**
- Consumes: `screen`, `nextContext`, `QuotaExceeded`, `ApiError` (Task 1); `cropRect`, `scaleOf`, `boxToPage` (Task 2)
- Produces:
  - `export async function translateTab(tabId: number, mode: "select"|"again", deps): Promise<void>` in `flow.js`. `deps = {ask(tabId,msg)→Promise<any>, capture()→Promise<ImageBitmap|{width,height}>, crop(bitmap,rect)→Promise<string /*b64*/>, store:{get(key),set(key,val)}, cfg()→Promise<{baseUrl,token,glossaryId}>, screen, fetch, badge(tabId,text)}`
  - Messages from service worker to content script: `{type:"select"}` → `{sel,scroll,viewportWidth}|null`; `{type:"hide"}` → `true` (removes the overlay and waits for 2 `requestAnimationFrame`s); `{type:"show", boxes:[{left,top,width,height,text}]}`; `{type:"error", message}`
  - `chrome.storage.session` keys: `ctx:<tabId>` (string[]), `sel:<tabId>` (`{sel,scroll,viewportWidth}`)

`manifest.json`: `manifest_version: 3`, `permissions: ["activeTab","scripting","storage"]`, `host_permissions: ["https://*.modal.run/*","http://127.0.0.1:8787/*"]` (the service worker fetch has no CORS problem), `background.service_worker: "src/background.js"` with `type: "module"`, `commands` `translate-select` (`Alt+Shift+T`) and `translate-again` (`Alt+Shift+R`), `action` (clicking it = select), `options_page: "options.html"`. Inject the content script with `chrome.scripting.executeScript` on demand (not on every page).

- [ ] **Step 1: Write the failing tests** (fake `deps` that record the call order)
  - `select flow`: ask `select` → capture → crop → screen → ask `show`; `ctx:<tabId>` is saved via `nextContext`
  - `hides overlay before capture`: in `again` mode the recorded order is `hide` before `capture`
  - `again without previous selection`: `sel:<tabId>` is missing → behaves like `select`
  - `user cancels selection`: ask `select` returns `null` → no capture, no screen
  - `quota shows hint`: `screen` throws `QuotaExceeded` → ask `error` with `HINTS[429]`, `/translate` is not called
  - `restricted page`: `ask` throws (`Cannot access a chrome:// URL`) → `badge(tabId,"!")` plus a message "This page cannot be translated", no throw
  - `context survives worker restart`: a new `store` loaded from the same data → `screen` receives the context from the previous run
  - `missing config`: `cfg()` has no token → error "Set server URL and token in the extension options" and no capture
- [ ] **Step 2:** `node --test` → FAIL
- [ ] **Step 3: Implement `flow.js`** as specified in Interfaces; `background.js` only wires up `chrome.*` (`captureVisibleTab` with `format:"png"`, `createImageBitmap`, `OffscreenCanvas.convertToBlob`, base64 encoding) and the command/action listeners.
- [ ] **Step 4: Implement `content.js`/`content.css`**: a dimmed frame you drag with the mouse (Esc cancels → `null`); show white boxes (`background:#fff`) on `document.body` with `position:absolute`, shrinking the font from 28 px down to 10 px until `scrollHeight <= clientHeight` (the same logic as `fit_font` in `desktop/dt_desktop/overlay.py`); clicking a box or pressing Esc removes the overlay. Guard against injecting twice with `window.__dtLoaded`.
- [ ] **Step 5: Implement `options.html`/`options.js`**: fields Server URL, Token (`type=password`), Glossary id (blank = null); save to `chrome.storage.local`; a "Test connection" button calls `GET /health`.
- [ ] **Step 6:** `node --test` → PASS (every test from Tasks 1–3)
- [ ] **Step 7: Commit** `feat(extension): MV3 worker, drag-select content script, options`

### Task 4: Manual end-to-end check, CI, docs

**Files:**
- Create: `.github/workflows/extension.yml` (follow the pattern of `shared.yml`: `paths: ["extension/**", ".github/workflows/extension.yml"]`, `actions/setup-node@v4` with `node-version: 24`, `working-directory: extension`, `run: node --test`)
- Create: `extension/README.md` (load unpacked, set options, shortcuts)
- Modify: `README.md`: change the P3 row in "Platforms and phases" to `done`, and add Chrome to the Status line

- [ ] **Step 1: Run against the mock:** start the mock server, load unpacked from `extension/`, set the options to `http://127.0.0.1:8787` / `dev-token`, open `tests/fixtures/synthetic/s001.png` in a tab → `Alt+Shift+T` → drag → you see a white box with `[TH] HELLO` over the frame.
- [ ] **Step 2: Check the Review Focus items by hand:** zoom to 125%, then `Alt+Shift+R` twice (the overlay must not get captured), scroll a long page, open `chrome://extensions` → badge `!`; with `DT_MOCK_QUOTA=1` → the 429 message appears.
- [ ] **Step 3: Ask the user for approval before testing against the real server**, then try one manga chapter and record the latency in the PR body.
- [ ] **Step 4: Commit** `docs(extension): readme, CI workflow` → push `feat/extension` → PR into `dev` with the `node --test` summary line in the body.
