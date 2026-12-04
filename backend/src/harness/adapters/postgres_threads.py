"""Postgres chats: the thread list on `sessions` and the stored turns in `thread_turns`."""

from __future__ import annotations

from datetime import datetime
from typing import Any, LiteralString
from uuid import UUID

from psycopg.rows import DictRow
from psycopg.types.json import Jsonb

from harness.adapters.postgres import Database
from harness.domain.threads import DEFAULT_TITLE, ThreadRecord, TurnRecord

_VISIBLE: LiteralString = "thread_id = %s AND user_id = %s AND deleted_at IS NULL"


def _thread(row: DictRow) -> ThreadRecord:
    return ThreadRecord(
        thread_id=row["thread_id"],
        user_id=row["user_id"],
        title=row["title"] if row["title"] is not None else DEFAULT_TITLE,
        named=row["title"] is not None,
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


class PgThreads:
    def __init__(self, db: Database) -> None:
        self._db = db

    async def create(self, user_id: UUID, thread_id: str, at: datetime) -> ThreadRecord:
        async with await self._db.connect() as conn:
            await conn.execute(
                "INSERT INTO sessions (thread_id, user_id, agent, created_at, updated_at)"
                " VALUES (%s, %s, '', %s, %s) ON CONFLICT (thread_id) DO NOTHING",
                (thread_id, user_id, at, at),
            )
        row = await self.get(user_id, thread_id)
        if row is None:  # the id was taken by someone else: ids are random, so this is a bug
            raise RuntimeError(f"thread id {thread_id} is not free")
        return row

    async def list_for_user(self, user_id: UUID) -> list[ThreadRecord]:
        async with await self._db.connect() as conn:
            cur = await conn.execute(
                "SELECT * FROM sessions WHERE user_id = %s AND deleted_at IS NULL"
                " ORDER BY updated_at DESC, thread_id",
                (user_id,),
            )
            return [_thread(r) for r in await cur.fetchall()]

    async def get(self, user_id: UUID, thread_id: str) -> ThreadRecord | None:
        async with await self._db.connect() as conn:
            cur = await conn.execute(
                "SELECT * FROM sessions WHERE " + _VISIBLE,
                (thread_id, user_id),
            )
            row = await cur.fetchone()
        return None if row is None else _thread(row)

    async def rename(self, user_id: UUID, thread_id: str, title: str) -> bool:
        return await self._changed("title = %s", (title,), thread_id, user_id)

    async def hide(self, user_id: UUID, thread_id: str, at: datetime) -> bool:
        return await self._changed("deleted_at = %s", (at,), thread_id, user_id)

    async def name_if_new(self, user_id: UUID, thread_id: str, title: str) -> None:
        async with await self._db.connect() as conn:
            await conn.execute(
                "UPDATE sessions SET title = %s WHERE " + _VISIBLE + " AND title IS NULL",
                (title, thread_id, user_id),
            )

    async def touch(self, user_id: UUID, thread_id: str, at: datetime) -> None:
        await self._changed("updated_at = %s", (at,), thread_id, user_id)

    async def _changed(
        self,
        assignment: LiteralString,
        values: tuple[Any, ...],  # Any: SQL parameters
        thread_id: str,
        user_id: UUID,
    ) -> bool:
        """Run one fixed UPDATE on a visible thread of this person; whether a row changed."""
        async with await self._db.connect() as conn:
            cur = await conn.execute(
                "UPDATE sessions SET " + assignment + " WHERE " + _VISIBLE,
                (*values, thread_id, user_id),
            )
            return cur.rowcount == 1


class PgTurns:
    def __init__(self, db: Database) -> None:
        self._db = db

    async def put(self, record: TurnRecord) -> None:
        async with await self._db.connect() as conn:
            await conn.execute(
                "INSERT INTO thread_turns (run_id, thread_id, user_id, user_message_id, user_text,"
                " items, created_at, updated_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)"
                " ON CONFLICT (run_id) DO UPDATE SET items = EXCLUDED.items,"
                " updated_at = EXCLUDED.updated_at WHERE thread_turns.user_id = EXCLUDED.user_id",
                (
                    record.run_id,
                    record.thread_id,
                    record.user_id,
                    record.user_message_id,
                    record.user_text,
                    Jsonb(record.items),
                    record.created_at,
                    record.updated_at,
                ),
            )

    async def get(self, user_id: UUID, run_id: str) -> TurnRecord | None:
        async with await self._db.connect() as conn:
            cur = await conn.execute(
                "SELECT * FROM thread_turns WHERE user_id = %s AND run_id = %s", (user_id, run_id)
            )
            row = await cur.fetchone()
        return None if row is None else TurnRecord.model_validate(row)

    async def list_for_thread(self, user_id: UUID, thread_id: str) -> list[TurnRecord]:
        async with await self._db.connect() as conn:
            cur = await conn.execute(
                "SELECT * FROM thread_turns WHERE user_id = %s AND thread_id = %s ORDER BY seq",
                (user_id, thread_id),
            )
            return [TurnRecord.model_validate(r) for r in await cur.fetchall()]
