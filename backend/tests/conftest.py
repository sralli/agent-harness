"""Shared fixtures: offline guard and a throwaway Postgres database per test session."""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import uuid
from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest
from psycopg import sql

MIGRATIONS = Path(__file__).resolve().parents[1] / "migrations"
_LOOPBACK = {"127.0.0.1", "::1", "localhost"}


def _docker_daemon_up() -> bool:
    if shutil.which("docker") is None:
        return False
    try:
        probe = subprocess.run(["docker", "info"], capture_output=True, timeout=15, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return probe.returncode == 0


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Tests marked `docker` need a Docker daemon; skip them cleanly when there is none."""
    wanted = [i for i in items if "docker" in i.keywords]
    if wanted and not _docker_daemon_up():
        skip = pytest.mark.skip(reason="no Docker daemon reachable")
        for item in wanted:
            item.add_marker(skip)


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests run offline: any connection beyond loopback or a unix socket fails."""
    real = socket.socket.connect

    def guarded(self: socket.socket, address: object) -> None:
        if isinstance(address, tuple) and str(address[0]) not in _LOOPBACK:  # pyright: ignore[reportUnknownArgumentType]
            raise AssertionError(f"network access in a test: {address!r}")
        real(self, address)  # type: ignore[arg-type]

    monkeypatch.setattr(socket.socket, "connect", guarded)


@pytest.fixture(scope="session")
def database_url() -> Iterator[str]:
    """A fresh migrated database. Needs Postgres: run `make check` (it starts one)."""
    admin = os.environ.get(
        "HARNESS_DB_ADMIN_URL", "postgresql://harness:harness@localhost:5432/postgres"
    )
    name = f"harness_test_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(admin, autocommit=True) as conn:
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    url = admin.rsplit("/", 1)[0] + "/" + name
    with psycopg.connect(url, autocommit=True) as conn:
        for path in sorted(MIGRATIONS.glob("[0-9][0-9][0-9][0-9]_*.sql")):
            conn.execute(path.read_text().encode())
    yield url
    with psycopg.connect(admin, autocommit=True) as conn:
        conn.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))


@pytest.fixture(autouse=True)
def outputs_in_tmp(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Document files go to a throwaway folder, never to backend/var/outputs."""
    monkeypatch.setattr("harness.api.wiring.DEFAULT_OUTPUT_DIR", tmp_path / "outputs")
