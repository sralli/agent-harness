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
import signal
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
API_PORT = int(
    os.environ.get("SHOTS_API_PORT", "8000")
)  # another port keeps a running demo app alone
WEB_PORT = int(os.environ.get("SHOTS_WEB_PORT", "3000"))
API, WEB = f"http://127.0.0.1:{API_PORT}", f"http://127.0.0.1:{WEB_PORT}"


def wait_for(url: str, seconds: int = 180) -> None:
    end = time.time() + seconds
    while time.time() < end:
        try:
            urllib.request.urlopen(url, timeout=3)
            return
        except OSError:
            time.sleep(1)
    raise RuntimeError(f"{url} did not come up")


def start_web(env: dict[str, str]) -> subprocess.Popen[bytes]:
    """`next start` in its own process group, so it can be stopped without touching any other app."""
    return subprocess.Popen(
        ["npx", "next", "start", "-p", str(WEB_PORT)],
        cwd=ROOT / "frontend",
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


def stop_web(web: subprocess.Popen[bytes]) -> None:
    os.killpg(web.pid, signal.SIGTERM)
    web.wait(timeout=30)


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
        jwt_secret=SecretStr("screenshots-only-secret-0123456789ab"), database_url=url
    )
    server = uvicorn.Server(
        uvicorn.Config(
            create_app(settings, {}, build_chat("fake", {})),
            host="127.0.0.1",
            port=API_PORT,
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
    env = {**os.environ, "HARNESS_API_URL": API}  # the rewrites are fixed at build time
    subprocess.run(
        ["npm", "run", "build"],
        cwd=ROOT / "frontend",
        check=True,
        stdout=subprocess.DEVNULL,
        env=env,
    )
    web = start_web(env)
    try:
        wait_for(f"{WEB}/sign-in")
        shots = ROOT / "scripts" / "screenshots.mjs"
        node_env = {**os.environ, "WEB_URL": WEB}
        return subprocess.run(
            ["node", str(shots), str(OUT)], check=False, env=node_env
        ).returncode
    finally:
        stop_web(web)
        server.should_exit = True


if __name__ == "__main__":
    sys.exit(main())
