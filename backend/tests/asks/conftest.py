"""Ask tests re-run package tests that share fixed ids (run ids, send keys).

Each one gets its own throwaway database, so a package test run twice never sees its own rows.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterator

import psycopg
import pytest
from psycopg import sql
from tests.conftest import MIGRATIONS


@pytest.fixture
def database_url() -> Iterator[str]:
    admin = os.environ.get(
        "HARNESS_DB_ADMIN_URL", "postgresql://harness:harness@localhost:5432/postgres"
    )
    name = f"harness_ask_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(admin, autocommit=True) as conn:
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    url = admin.rsplit("/", 1)[0] + "/" + name
    with psycopg.connect(url, autocommit=True) as conn:
        for path in sorted(MIGRATIONS.glob("[0-9][0-9][0-9][0-9]_*.sql")):
            conn.execute(path.read_text().encode())
    yield url
    with psycopg.connect(admin, autocommit=True) as conn:
        conn.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))
