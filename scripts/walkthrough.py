"""Record the demo walkthrough: `make walkthrough` (Playwright, local Postgres, Chrome or Chromium).

The real API (fake model) runs as its own process so it can be restarted mid-demo, as the brief's
change-and-recovery demo asks. Part 1 in the browser: sign in, Research, Patent, select, approve,
apply the change files. Then the API process is stopped and started again on the same database.
Part 2: the chat is reopened, the blocked work and the recheck button are still there, a person
presses Recheck affected work. Each part is saved as a video under recordings/walkthrough/.

WALKTHROUGH_HEADED=1 shows the browser while it records. WALKTHROUGH_KEEP_OPEN=1 leaves the API and
the web app running at the end so a person can keep using the chat.
Run from `backend/` with PYTHONPATH=src:. (the Makefile does that).
"""

from __future__ import annotations

import json
import os
import secrets
import subprocess
import sys
import urllib.request

from screenshots import (  # pyright: ignore[reportMissingImports]  # sibling script, run from scripts/
    API,
    API_PORT,
    ROOT,
    WEB,
    fresh_database,
    start_web,
    stop_web,
    wait_for,
)

LIVE = (
    os.environ.get("WALKTHROUGH_MODEL") == "live"
)  # live Claude; needs ANTHROPIC_API_KEY
OUT = ROOT / "recordings" / ("walkthrough-live" if LIVE else "walkthrough")
JWT_ENV = "WALKTHROUGH_JWT"  # random per run, shared by both API processes so sign-ins survive


def serve(url: str) -> None:
    """The API process: the same app the screenshots use, on a database that outlives it."""
    import uvicorn
    from harness.api.app import create_app
    from harness.api.settings import Settings
    from pydantic import SecretStr

    settings = Settings(
        jwt_secret=SecretStr(os.environ[JWT_ENV]),
        database_url=url,
        model_mode="live" if LIVE else "fake",
    )
    # Postgres stores, so they outlive the process. A factory: the Postgres checkpointer must be
    # built inside uvicorn's event loop.
    uvicorn.run(
        lambda: create_app(
            settings, os.environ if LIVE else {}
        ),  # the key reaches live only
        factory=True,
        host="127.0.0.1",
        port=API_PORT,
        log_level="warning",
    )


def start_api(url: str) -> subprocess.Popen[bytes]:
    api = subprocess.Popen(
        [sys.executable, __file__, "serve", url], env=os.environ.copy()
    )
    wait_for(f"{API}/docs")
    return api


def drive(phase: str, state: str) -> int:
    shots = ROOT / "scripts" / "walkthrough.mjs"
    return subprocess.run(
        ["node", str(shots), phase, str(OUT), state],
        check=False,
        env={**os.environ, "WEB_URL": WEB},
    ).returncode


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    if LIVE and not os.environ.get("ANTHROPIC_API_KEY"):
        print(
            "WALKTHROUGH_MODEL=live needs ANTHROPIC_API_KEY in the shell",
            file=sys.stderr,
        )
        return 2
    if not LIVE:
        os.environ["ANTHROPIC_API_KEY"] = ""
    os.environ[JWT_ENV] = secrets.token_urlsafe(32)
    url = fresh_database("harness_walkthrough")
    api = start_api(url)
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
    keep = os.environ.get("WALKTHROUGH_KEEP_OPEN") == "1"
    state = str(OUT / "state.json")
    try:
        wait_for(f"{WEB}/sign-in")
        if drive("before-restart", state) != 0:
            return 1
        print("restarting the API process on the same database", flush=True)
        api.terminate()
        api.wait(timeout=30)
        api = start_api(url)
        return drive("after-restart", state)
    finally:
        for path in (state, f"{state}.url"):
            if os.path.exists(path):
                os.remove(
                    path
                )  # the session token and the chat address; never left on disk
        if keep:
            print(
                f"left running: {WEB}/chat (API pid {api.pid}, web pid {web.pid})",
                flush=True,
            )
        else:
            stop_web(web)
            api.terminate()


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "serve":
        serve(sys.argv[2])
    else:
        sys.exit(main())
