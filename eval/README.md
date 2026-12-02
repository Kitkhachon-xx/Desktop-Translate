# eval

`run_eval.py` posts every image of a fixture set to `/screen`, then reports box-matched CER (IoU >= 0.3) and warm latency to `eval/reports/<date>-<set>.md`. Exits non-zero if CER > 0.10, p95 > 3000 ms or any request failed.

    export UV_PROJECT_ENVIRONMENT=~/.venvs/dt-server    # shared server venv
    # mock (expected FAIL: it always answers "HELLO"):
    (cd shared && DT_API_TOKEN=dev-token uv run uvicorn mock.mock_server:app --port 8000) &
    DT_API_TOKEN=dev-token uv run --project server --python 3.11 python eval/run_eval.py --url http://127.0.0.1:8000 --set synthetic
    # deployed Modal app (costs credit; token from your env, never committed):
    uv run --project server --python 3.11 python eval/run_eval.py --url https://<workspace>--<app>-web.modal.run --set synthetic
