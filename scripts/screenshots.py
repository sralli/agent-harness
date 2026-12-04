"""Take the README screenshots: `make screenshots` (Playwright, Chromium, local Postgres).

Starts the real API (fake model) and the Next.js app, drives the chat in a browser, types the
change command into the chat (the app applies the two change files itself), then clicks the recheck
button, and shoots each step.
Run from `backend/` with PYTHONPATH=src:. (the Makefile does that).
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import threading
import time
import urllib.request

import uvicorn
from harness.adapters.postgres import Database, apply_migrations
from harness.api.app import create_app
from harness.api.settings import Settings
from harness.api.wiring import BACKEND, build_chat
from pydantic import SecretStr

ROOT = BACKEND.parent
OUT = ROOT / "docs" / "screenshots"
API, WEB = "http://127.0.0.1:8000", "http://127.0.0.1:3000"


def wait_for(url: str, seconds: int = 180) -> None:
    end = time.time() + seconds
    while time.time() < end:
        try:
            urllib.request.urlopen(url, timeout=3)
            return
        except OSError:
            time.sleep(1)
    raise RuntimeError(f"{url} did not come up")


def fresh_database(name: str = "harness_shots") -> str:
    admin = (
        subprocess.run(
            [str(ROOT / "scripts" / "ensure_postgres.sh")],
            capture_output=True,
            text=True,
            check=True,
        )
        .stdout.strip()
        .splitlines()[-1]
    )
    import psycopg
    from psycopg import sql

    with psycopg.connect(admin, autocommit=True) as conn:
        conn.execute(sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(name)))
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    url = admin.rsplit("/", 1)[0] + f"/{name}"
    asyncio.run(apply_migrations(Database(url), BACKEND / "migrations"))
    return url


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    os.environ["ANTHROPIC_API_KEY"] = ""
    url = fresh_database()
    settings = Settings(
        jwt_secret=SecretStr("screenshots-only-secret"), database_url=url
    )
    server = uvicorn.Server(
        uvicorn.Config(
            create_app(settings, {}, build_chat("fake", {})),
            host="127.0.0.1",
            port=8000,
            log_level="warning",
        )
    )
    threading.Thread(target=server.run, daemon=True).start()
    wait_for(f"{API}/docs")
    body = json.dumps(
        {"email": "reviewer@example.com", "password": "correct-horse-battery"}
    )
    req = urllib.request.Request(
        f"{API}/auth/register", body.encode(), {"Content-Type": "application/json"}
    )
    urllib.request.urlopen(req).read()
    subprocess.run(
        ["npm", "run", "build"],
        cwd=ROOT / "frontend",
        check=True,
        stdout=subprocess.DEVNULL,
    )
    web = subprocess.Popen(
        ["npx", "next", "start", "-p", "3000"], cwd=ROOT / "frontend",
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )  # fmt: skip
    try:
        wait_for(f"{WEB}/sign-in")
        shots = ROOT / "scripts" / "screenshots.mjs"
        return subprocess.run(["node", str(shots), str(OUT)], check=False).returncode
    finally:
        web.terminate()
        subprocess.run(["pkill", "-f", "next-server"], check=False)
        server.should_exit = True


if __name__ == "__main__":
    sys.exit(main())
