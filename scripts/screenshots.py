"""Take the README screenshots: `make screenshots` (Playwright, Chromium, local Postgres).

Starts the real API (fake model) and the Next.js app, drives the chat in a browser, applies the
two change files through the change tracker over the same stores, and shoots the stale view.
Run from `backend/` with PYTHONPATH=src:. (the Makefile does that).
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path
from uuid import UUID

import uvicorn
from harness.adapters.postgres import Database, apply_migrations
from harness.api.app import create_app
from harness.api.settings import Settings
from harness.api.wiring import BACKEND, ChatStack, build_chat
from harness.core.changes import ChangeTracker, ImpactedInput, MemberImpacts
from harness.core.changes.models import CollectionDelta, MemberChange
from harness.domain.records import RunRecord
from harness.domain.types import VersionRef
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


def fresh_database() -> str:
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
    name = "harness_shots"
    import psycopg

    with psycopg.connect(admin, autocommit=True) as conn:
        conn.execute(f"DROP DATABASE IF EXISTS {name}")
        conn.execute(f"CREATE DATABASE {name}")
    url = admin.rsplit("/", 1)[0] + f"/{name}"
    asyncio.run(apply_migrations(Database(url), BACKEND / "migrations"))
    return url


class Index:
    def __init__(self, runs: list[RunRecord], users: list[UUID]) -> None:
        self._runs, self._users = runs, users

    async def user_ids(self) -> list[UUID]:
        return self._users

    async def runs_for_user(self, user_id: UUID) -> list[RunRecord]:
        return [r for r in self._runs if r.user_id == user_id]


class NoRecheck:
    async def start(
        self, user_id: UUID, thread_id: str, reason: str, stale: list[VersionRef]
    ) -> str:
        return f"recheck-{thread_id}"


async def apply_changes(chat: ChatStack, user: UUID, thread: str) -> None:
    """The two change files, through the tracker, over the stores the API uses."""
    rows = await chat.artifacts.list_for_user(user)
    forms = [r for r in rows if r.kind == "form"]
    by_candidate: dict[str, list[str]] = {}
    for r in forms:
        found = re.search(r"INV-\d+", r.content)
        by_candidate.setdefault(found.group(0) if found else "?", []).append(
            r.artifact_id
        )
    changes = BACKEND / "fixtures" / "changes"
    ch1 = json.loads((changes / "new_family_E.json").read_text())
    ch2 = json.loads((changes / "new_contributor.json").read_text())
    table: dict[str, list[ImpactedInput]] = {}
    closer = [
        ImpactedInput(
            input_id=f, reason=f"{ch1['change_id']}: closer prior art to {inv}"
        )
        for inv in ch1["family"]["relates_to"]
        for f in by_candidate.get(inv, [])
    ]
    for key in [
        ch1["family"]["family_id"],
        *(p["publication_id"] for p in ch1["publications"]),
    ]:
        table[key] = closer
    person = ch2["contributor"]
    table[person["person_id"]] = [
        ImpactedInput(
            input_id=f,
            reason=f"outside contributor {person['person_id']} on {inv}; agreement unknown",
            counsel_question=f"Counsel: confirm {person['person_id']}'s contribution to {inv}",
        )
        for inv in person["inventions"]
        for f in by_candidate.get(inv, [])
    ]
    runs = await chat.runs.list_for_thread(user, thread)
    tracker = ChangeTracker(
        MemberImpacts(table), Index(runs, [user]), chat.artifacts, chat.steps,
        chat.approvals, chat.buffer, NoRecheck(), chat.clock,
    )  # fmt: skip
    old, new = VersionRef(id="world", version=1), VersionRef(id="world", version=2)
    delta = CollectionDelta(
        collection="world", old=old, new=new,
        changes=[MemberChange(member_id=m, kind="added") for m in table],
    )  # fmt: skip
    outcome = await tracker.apply(delta)
    print(
        "stale:",
        [str(r) for w in outcome.work for r in w.artifacts],
        "forms:",
        by_candidate,
    )


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    os.environ["ANTHROPIC_API_KEY"] = ""
    url = fresh_database()
    settings = Settings(
        jwt_secret=SecretStr("screenshots-only-secret"), database_url=url
    )
    chat = build_chat("fake", {})
    server = uvicorn.Server(
        uvicorn.Config(
            create_app(settings, {}, chat),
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
    user_id = json.loads(urllib.request.urlopen(req).read())["id"]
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
        state = Path(tempfile.mkdtemp()) / "state.json"
        shots = ROOT / "scripts" / "screenshots.mjs"
        run = lambda phase: subprocess.run(
            ["node", str(shots), phase, str(OUT), str(state)], check=False
        )
        if run("run").returncode != 0:
            return 1
        session = json.loads(
            json.loads(state.read_text())["origins"][0]["localStorage"][1]["value"]
        )
        asyncio.run(apply_changes(chat, UUID(user_id), session["threadId"]))
        return run("change").returncode
    finally:
        web.terminate()
        subprocess.run(["pkill", "-f", "next-server"], check=False)
        server.should_exit = True


if __name__ == "__main__":
    sys.exit(main())
