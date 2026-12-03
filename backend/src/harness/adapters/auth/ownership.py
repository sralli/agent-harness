"""Who owns a thread: reads `sessions.user_id`."""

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
