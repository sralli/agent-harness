"""R46: no secrets in code, logs or recordings, and the offline guard really blocks."""

import re
import socket
import subprocess
import sys
from pathlib import Path

import pytest
from tests.support import make_ctx

from harness.api.wiring import build

ROOT = Path(__file__).resolve().parents[3]
KEYS = re.compile(
    r"sk-ant-[A-Za-z0-9_-]{8,}|\bsk-[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{30,}"
)


def test_secret_scan_over_the_repo_is_clean() -> None:
    done = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "secret_scan.py")],
        cwd=ROOT, capture_output=True, text=True, check=False,
    )  # fmt: skip
    assert done.returncode == 0, done.stdout


def test_recordings_contain_no_key_shaped_text() -> None:
    files = [
        p
        for d in ("recordings", "backend/recordings")
        for p in (ROOT / d).rglob("*")
        if p.is_file()
    ]
    for path in files:
        assert not KEYS.search(path.read_text(errors="ignore")), path


async def test_run_records_and_logs_carry_no_key_even_when_the_environment_has_one(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    secret = "sk-ant-" + "A1b2C3d4E5f6G7h8I9j0"
    monkeypatch.setenv("ANTHROPIC_API_KEY", secret)
    wired = build(None)
    with caplog.at_level("DEBUG"):
        ctx = make_ctx(call_site={"code_hash": "h", "position": 0})
        res = await wired.gateway.call(ctx, "docs.list", {"query": "calibration"})
    rows = await wired.tool_calls.list_for_run(ctx.user_id, "r1")
    blob = caplog.text + res.model_dump_json() + "".join(r.model_dump_json() for r in rows)
    assert secret not in blob


def test_the_offline_guard_blocks_a_connection_beyond_loopback() -> None:
    with pytest.raises(AssertionError, match="network access"):
        socket.socket().connect(("203.0.113.9", 443))
