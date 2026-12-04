# make setup | app | check | test | test-fast | coverage | demo | record | eval-routing | compare-modes | compare-modes-live
SHELL := /bin/bash
UV := uv --project backend
ADMIN_URL = $(shell scripts/ensure_postgres.sh)

.PHONY: walkthrough-live examples app walkthrough compare-modes compare-modes-live screenshots setup check test test-fast coverage demo record demo-crash lint types imports secrets frontend-check eval-routing

setup:
	$(UV) sync
	cd frontend && npm ci --no-audit --no-fund
	@if [ -d .git ] && command -v pre-commit >/dev/null; then pre-commit install; fi

check: lint types imports secrets frontend-check test

lint:
	$(UV) run ruff check backend scripts
	$(UV) run ruff format --check backend scripts

types:
	cd backend && uv run pyright

imports:
	cd backend && PYTHONPATH=src:. uv run lint-imports

secrets:
	python3 scripts/secret_scan.py

frontend-check:
	cd frontend && npm run lint && npm run typecheck && npm test

test:
	HARNESS_DB_ADMIN_URL="$(ADMIN_URL)" $(UV) run pytest backend/tests -q

test-fast:  # no Postgres needed: skips tests marked db
	$(UV) run pytest backend/tests -q -m "not db"

coverage:
	@HARNESS_DB_ADMIN_URL="$(ADMIN_URL)" $(UV) run pytest backend/tests/asks -q \
	  --junitxml=coverage-junit.xml -p no:cacheprovider >/dev/null || true
	@$(UV) run python scripts/coverage_report.py coverage-junit.xml

app:  # the chat app: Postgres, migrations, API on :8000 and web on :3000 (APP_API_PORT, APP_WEB_PORT); Ctrl-C stops both
	@scripts/run_app.sh

demo:  # the whole story on the fake model: offline, no database, a few seconds
	cd backend && PYTHONPATH=src:. uv run python ../scripts/demo.py

record:  # the same story on live Claude; needs ANTHROPIC_API_KEY in your shell; see docs/recording.md
	cd backend && PYTHONPATH=src:. uv run python ../scripts/demo.py --live ../recordings/claude_run.json

walkthrough:  # records the demo as two videos in recordings/walkthrough/ with an API restart between; WALKTHROUGH_HEADED=1 shows the browser
	cd backend && PYTHONPATH=src:. uv run python ../scripts/walkthrough.py

examples:  # docs/examples/*.md from a fake-model chat (no database, no key)
	cd backend && PYTHONPATH=src:. uv run python ../scripts/examples.py

walkthrough-live:  # the same walkthrough on live Claude into recordings/walkthrough-live/; needs ANTHROPIC_API_KEY
	cd backend && WALKTHROUGH_MODEL=live PYTHONPATH=src:. uv run python ../scripts/walkthrough.py

screenshots:  # real API + Next.js + Playwright; writes docs/screenshots/*.png (needs Postgres)
	cd backend && PYTHONPATH=src:. uv run python ../scripts/screenshots.py

compare-modes:  # the demo story in code mode and tool mode on the fake model; writes docs/evals/mode-comparison.md
	cd backend && PYTHONPATH=src:. uv run python ../scripts/compare_modes.py

compare-modes-live:  # both modes on live Claude; needs ANTHROPIC_API_KEY in your shell; writes docs/evals/mode-comparison-live.md
	cd backend && PYTHONPATH=src:. uv run python ../scripts/compare_modes_live.py

demo-crash:  # the older thin-path crash demo; needs Postgres
	@export HARNESS_DATABASE_URL="$$(echo '$(ADMIN_URL)' | sed 's#/postgres$$#/harness_demo#')"; \
	  psql "$(ADMIN_URL)" -qc "DROP DATABASE IF EXISTS harness_demo" -c "CREATE DATABASE harness_demo"; \
	  cd backend && export PYTHONPATH=src:. && \
	  uv run python -m harness.api.demo migrate && \
	  echo "--- run 1: killed after the skill saved its artifact" && \
	  (uv run python -m harness.api.demo run --crash-at after_work:run_skill; echo "exit $$?") && \
	  echo "--- run 2: restart resumes from the Postgres checkpoint" && \
	  uv run python -m harness.api.demo run

eval-routing:  # routing eval: cheap router vs Opus labels (WP13)
	cd backend && PYTHONPATH=src:. uv run python -m evals.routing.run
