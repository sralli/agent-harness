"""Who owns a thread: `sessions.user_id`, claimed by the first user who uses the thread id.

Kept in Postgres so ownership survives a restart: an in-memory map would let any signed-in
user claim another user's thread after the API restarts.
"""

from __future__ import annotations

from uuid import UUID

from harness.adapters.postgres import Database


class PgThreadOwners:
    def __init__(self, db: Database) -> None:
        self._db = db

    async def owner_of(self, thread_id: str) -> UUID | None:
        """The owner's id, or None when the thread does not exist."""
        async with await self._db.connect() as conn:
            cur = await conn.execute(
                "SELECT user_id FROM sessions WHERE thread_id = %s", (thread_id,)
            )
            row = await cur.fetchone()
        return None if row is None else row["user_id"]

    async def claim(self, user_id: UUID, thread_id: str) -> bool:
        """Register the thread for this user if new. False when another user owns it, or when
        the owner has deleted it from the list (it is hidden, not reused)."""
        async with await self._db.connect() as conn:
            await conn.execute(
                "INSERT INTO sessions (thread_id, user_id, agent) VALUES (%s, %s, '')"
                " ON CONFLICT (thread_id) DO NOTHING",
                (thread_id, user_id),
            )
            cur = await conn.execute(
                "SELECT user_id, deleted_at FROM sessions WHERE thread_id = %s", (thread_id,)
            )
            row = await cur.fetchone()
        return row is not None and row["user_id"] == user_id and row["deleted_at"] is None
