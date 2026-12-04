# AGENTS.md

Screen-translation tool, English → Thai: Modal-hosted FastAPI gateway that sends each screenshot to Gemini (OCR + translation in one call), plus PC, Chrome-extension and Android clients. Read `README.md` for the layout.

## Before you start a task

1. Find your task in `docs/superpowers/plans/2026-11-26-p0-p1-contract-server.md`. Its **Interfaces** block is the contract with neighbouring tasks: use those exact names, signatures and types.
2. Work on the task's `feat/*` branch, in your own git worktree when other agents are active.
3. Move your issue on the GitHub Project "Desktop-Translate Board" to **In Progress**:
   `gh project item-edit` (look up the item and the Status field ids with `gh project item-list` / `gh project field-list`).

## While working

- **Test-first, always.** Write the failing test, watch it go red, implement, watch it go green. A task is deliverable only when every test in its folder passes locally (`uv run --python 3.11 pytest -q`).
- **Contract is the source of truth.** Request/response shapes come from `shared/dt_contract/models.py`. When a model changes, regenerate `shared/openapi.json` (`uv run python -m dt_contract.export`) in the same commit.
- **Deploys and live calls cost credit or quota.** Run `modal deploy`, `modal run`, any `@pytest.mark.modal` test or a live Gemini call only after the user approves in chat. Use fakes and the mock server (`shared/mock/`) everywhere else. The gateway stays a CPU-only Modal function. The only GPU class is Plan B's `TyphoonService` (`gpu="T4"`, `max_containers=1`, `scaledown_window=120`); do not add others.
- Secrets come from Modal Secrets `dt-auth` (`DT_API_TOKEN`) and `gemini` (`GEMINI_API_KEY`); keep them out of the repo.
- A shortcut with a known limit gets a comment: `# shortcut: <limit>, <when to upgrade>`.
- If the plan leaves a decision open that changes behaviour the user would notice (model swap, metric miss, contract change), stop and report it instead of choosing.

## Delivering

1. Run the full test suite for the folder you touched; paste the summary line into the PR body.
2. Commit with Conventional Commits (`feat(server-ocr): ...`, `test(fixtures): ...`).
3. Push and open a PR into **`dev`** (never `main`). PR body: task id, what changed, test output, measured numbers (CER, latency) when the task has them.
4. Move the issue to **Review**. The orchestrator moves it to **Done** after the review passes and the PR merges.

`dev → main` merges only after the eval in Task 9 passes (CER ≤ 10%, warm p95 ≤ 3 s).
