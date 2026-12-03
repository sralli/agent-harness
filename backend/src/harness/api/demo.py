"""CLI for the thin path: `python -m harness.api.demo migrate|run|show`.

`run` resumes a run when its checkpoint exists. `--crash-at POINT` kills the process there.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys

from harness.adapters.postgres import Database, apply_migrations
from harness.api.wiring import BACKEND, build


def _crash_hook(point: str | None):  # noqa: ANN202
    def hook(current: str) -> None:
        if current == point:
            os._exit(137)  # a hard kill: nothing is flushed or cleaned up

    return hook


async def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("command", choices=["migrate", "run", "show"])
    p.add_argument("--user", default="demo-user")
    p.add_argument("--run", default="demo-run")
    p.add_argument("--message", default="Who already solves room occupancy sensing?")
    p.add_argument("--crash-at")
    args = p.parse_args(argv)
    url = os.environ.get("HARNESS_DATABASE_URL")
    if url is None:
        print("HARNESS_DATABASE_URL is not set", file=sys.stderr)
        return 2
    if args.command == "migrate":
        print(await apply_migrations(Database(url), BACKEND / "migrations"))
        return 0
    wired = build(url, _crash_hook(args.crash_at))
    if args.command == "run":
        await wired.path.run(args.user, args.run, args.message)
    for s in await wired.steps.list_for_run(args.user, args.run):
        print(f"{s.step_id:>14} {s.phase:<10} {s.status.value:<8} attempt={s.attempt} {s.outputs}")
    for a in await wired.artifacts.list_for_user(args.user):
        print(f"artifact {a.artifact_id}@{a.version} {a.kind}")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main(sys.argv[1:])))
