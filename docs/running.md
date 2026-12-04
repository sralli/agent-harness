# Running the harness

Everything here runs from the repo root. Needs Python 3.12 with [uv](https://docs.astral.sh/uv/) and Node 20 or newer. Postgres 16 is needed by `make app` and `make test`. Docker is needed only for the sandbox container tests, which skip themselves without a daemon.

## Make targets

| Target | What it does |
|---|---|
| `make setup` | Installs backend (uv) and frontend (npm ci) dependencies and the pre-commit hook. |
| `make app` | Starts Postgres, applies migrations to the `harness_app` database, starts the API and the web app. Ctrl-C stops both. |
| `make demo` | The whole story on the fake model: offline, no database, a few seconds. See [demo.md](demo.md). |
| `make test` | All backend tests, starting Postgres if needed. |
| `make test-fast` | Backend tests without Postgres (skips tests marked `db`). |
| `make check` | The pull request gate: lint, types, import rules, secret scan, frontend checks, tests. |
| `make lint`, `make types`, `make imports`, `make secrets`, `make frontend-check` | The single steps of `make check`. |
| `make coverage` | Runs the per-ask tests and prints pass or fail for each brief ask. See [asks.md](asks.md). |
| `make record` | Runs the demo story on live Claude and writes `recordings/claude_run.json`. Needs `ANTHROPIC_API_KEY`. See [recording.md](recording.md). |
| `make eval-routing` | Routing eval against Opus labels. See [evals/routing.md](evals/routing.md). |
| `make compare-modes` | Code mode against tool mode on the fake model. Writes [evals/mode-comparison.md](evals/mode-comparison.md). |
| `make compare-modes-live` | The same on live Claude. Writes [evals/mode-comparison-live.md](evals/mode-comparison-live.md). Needs a key. |
| `make examples` | Regenerates [examples/](examples) from a fake-model chat. No database, no key. |
| `make screenshots` | Real API, web app and Playwright; writes `docs/screenshots/*.png`. Needs Postgres. |
| `make walkthrough` | Records the demo in the browser as two videos in `recordings/walkthrough/`, with an API restart between. `WALKTHROUGH_HEADED=1` shows the browser. |
| `make demo-crash` | An older demo that kills the process mid-step and resumes from the Postgres checkpoint. Needs Postgres. |

## Ports

`make app` uses `:8000` for the API and `:3000` for the web app. Set `APP_API_PORT` and `APP_WEB_PORT` to move them. The web app is built with the API address, so the two always match.

## Environment variables

Nothing loads `.env`. Export what you want in your shell (see `.env.example`). `make app` fills in a database, a random `HARNESS_JWT_SECRET` and the fake model on its own.

| Variable | Meaning | Default |
|---|---|---|
| `HARNESS_DATABASE_URL` | Postgres URL for the API | `make app` uses `harness_app` |
| `HARNESS_JWT_SECRET` | Login token secret, at least 32 bytes (`openssl rand -hex 32`) | random in `make app` |
| `HARNESS_MODEL_MODE` | `fake`, `replay` (recorded run, `HARNESS_RECORDINGS_DIR`) or `live` | `fake` |
| `ANTHROPIC_API_KEY` | Needed for `live`. Read from the environment only. | none |
| `HARNESS_EXECUTION_MODE` | `code` (small programs in the sandbox) or `tools` (one model call per tool call) | `code` |
| `HARNESS_CODE_WRITER` | In code mode: `model` (the model writes each skill step's code, up to 3 attempts, then the tested script runs as a fallback) or `script` (the tested scripts run directly) | `model` |
| `HARNESS_OUTPUT_DIR` | Where documents are also written, under `<user id>/<document id>/` | `backend/var/outputs` |
| `HARNESS_DB_ADMIN_URL` | A Postgres superuser URL for tests and `make app` | local or Docker Postgres |
| `HARNESS_TRIM_TOKENS`, `HARNESS_TRIM_KEEP_RECENT`, `HARNESS_TRIM_MIN_FREE_TOKENS`, `HARNESS_IDLE_COMPACT_SECONDS`, `HARNESS_SUMMARY_TOKENS` | Tool mode context settings: trim old tool results, compact when the cache is cold, summarise very long history | 40000, 6, 20000, 300, 500000 |

## Live mode

```
export ANTHROPIC_API_KEY=...
HARNESS_MODEL_MODE=live make app
```

Decisions use Sonnet 5.5; routing and cheap checks use Haiku 5.5. Tool mode on live Claude is slow and uses many tokens; see the comparison in the [README](../README.md#evidence).

## Troubleshooting

* **Postgres login fails.** Something else answers on port 5432. Set `HARNESS_DB_ADMIN_URL` to a superuser URL, or stop it and let the script use `docker compose up -d postgres`.
* **The page loads but the API is not found.** The web app was built for another API port. Stop it and run `make app` again with the same `APP_API_PORT`.
* **Sign-up fails on a second run.** Accounts persist in the `harness_app` database. Sign in, or use another email.
* **Docker tests skipped.** There is no Docker daemon. This is expected in CI and cloud sessions.
* **`make test` is slow.** `make test-fast` skips the Postgres tests.
