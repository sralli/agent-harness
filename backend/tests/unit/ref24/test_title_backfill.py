"""Migration 3501: a chat from before the threads migration is titled by its first message."""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest
from psycopg import sql
from psycopg.types.json import Jsonb

pytestmark = pytest.mark.db

MIGRATIONS = Path(__file__).resolve().parents[3] / "migrations"
BACKFILL = MIGRATIONS / "3501_thread_titles_backfill.sql"
USER = uuid.uuid4()


@pytest.fixture
def old_database() -> Iterator[psycopg.Connection[tuple[object, ...]]]:
    """A database migrated before the backfill, with the table LangGraph keeps checkpoints in."""
    admin = os.environ.get(
        "HARNESS_DB_ADMIN_URL", "postgresql://harness:harness@localhost:5432/postgres"
    )
    name = f"harness_backfill_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(admin, autocommit=True) as conn:
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    conn = psycopg.connect(admin.rsplit("/", 1)[0] + "/" + name, autocommit=True)
    for path in sorted(MIGRATIONS.glob("[0-9][0-9][0-9][0-9]_*.sql")):
        if path != BACKFILL:
            conn.execute(path.read_bytes())
    conn.execute("CREATE TABLE checkpoints (thread_id text, checkpoint_id text, checkpoint jsonb)")
    yield conn
    conn.close()
    with psycopg.connect(admin, autocommit=True) as drop:
        drop.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))


def start_chat(
    conn: psycopg.Connection[tuple[object, ...]], thread: str, messages: list[str]
) -> None:
    conn.execute(
        "INSERT INTO sessions (thread_id, user_id, agent) VALUES (%s, %s, 'research')",
        (thread, USER),
    )
    conn.execute(
        "INSERT INTO runs (run_id, thread_id, user_id, agent, status, created_at, updated_at)"
        " VALUES (%s, %s, %s, 'research', 'done', now(), now())",
        (f"run-{thread}", thread, USER),
    )
    for n, message in enumerate(messages):
        value = Jsonb({"channel_values": {"message": message}})
        conn.execute(
            "INSERT INTO checkpoints VALUES (%s, %s, %s)", (f"run-{thread}", f"cp{n}", value)
        )


def title(conn: psycopg.Connection[tuple[object, ...]], thread: str) -> object:
    row = conn.execute("SELECT title FROM sessions WHERE thread_id = %s", (thread,)).fetchone()
    return None if row is None else row[0]


def test_an_old_chat_takes_its_title_from_its_first_message(
    old_database: psycopg.Connection[tuple[object, ...]],
) -> None:
    start_chat(old_database, "t-old", ["", "Research who already solves  room occupancy sensing."])
    start_chat(old_database, "t-none", [""])
    start_chat(old_database, "t-named", ["Something else"])
    old_database.execute("UPDATE sessions SET title = 'Kept name' WHERE thread_id = 't-named'")
    old_database.execute(BACKFILL.read_bytes())
    assert title(old_database, "t-old") == "Research who already solves room occupancy sensing."
    assert title(old_database, "t-none") is None  # no stored message: it still reads New chat
    assert title(old_database, "t-named") == "Kept name"


def test_a_database_without_checkpoints_is_left_alone(
    old_database: psycopg.Connection[tuple[object, ...]],
) -> None:
    old_database.execute("DROP TABLE checkpoints")
    old_database.execute(BACKFILL.read_bytes())
