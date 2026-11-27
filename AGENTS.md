# AGENTS.md

Screen-translation tool, English → Thai: Modal-hosted FastAPI server (OCR + LLM) plus PC, Chrome-extension and Android clients. Read `README.md` for the layout.

## Before you start a task

1. Find your task in `docs/superpowers/plans/2026-11-26-p0-p1-contract-server.md`. Its **Interfaces** block is the contract with neighbouring tasks: use those exact names, signatures and types.
2. Work on the task's `feat/*` branch, in your own git worktree when other agents are active.
3. Move your issue on the GitHub Project "Desktop-Translate Board" to **In Progress**:
   `gh project item-edit` (look up the item and the Status field ids with `gh project item-list` / `gh project field-list`).

## While working

- **Test-first, always.** Write the failing test, watch it go red, implement, watch it go green. A task is deliverable only when every test in its folder passes locally (`uv run --python 3.11 pytest -q`).
- **Contract is the source of truth.** Request/response shapes come from `shared/dt_contract/models.py`. When a model changes, regenerate `shared/openapi.json` (`uv run python -m dt_contract.export`) in the same commit.
- **Modal costs real credit.** Run `modal deploy`, `modal run` or any `@pytest.mark.modal` test only after the user approves in chat. Use fakes and the mock server (`shared/mock/`) everywhere else. GPU settings stay `gpu="L4"`, `max_containers=1`, `scaledown_window=120`; OCR recognition shares the single L4 `GpuService` container — never add a second GPU class.
- Secrets come from Modal Secret `dt-auth` / env `DT_API_TOKEN`; keep them out of the repo.
- A shortcut with a known limit gets a comment: `# shortcut: <limit>, <when to upgrade>`.
- If the plan leaves a decision open that changes behaviour the user would notice (model swap, metric miss, contract change), stop and report it instead of choosing.

## Delivering

1. Run the full test suite for the folder you touched; paste the summary line into the PR body.
2. Commit with Conventional Commits (`feat(server-ocr): ...`, `test(fixtures): ...`).
3. Push and open a PR into **`dev`** (never `main`). PR body: task id, what changed, test output, measured numbers (CER, latency) when the task has them.
4. Move the issue to **Review**. The orchestrator moves it to **Done** after the review passes and the PR merges.

`dev → main` merges only after the eval in Task 9 passes (CER ≤ 10%, warm p95 ≤ 3 s).
