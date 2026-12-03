"""Postgres adapters: migrations, StepStore, ArtifactStore, CheckpointStore."""

from __future__ import annotations

from pathlib import Path

from psycopg import AsyncConnection
from psycopg.rows import DictRow, dict_row
from psycopg.types.json import Jsonb

from harness.domain.records import ArtifactRecord, CheckpointRecord, StepRecord


class Database:
    """Opens short-lived autocommit connections. No pool, no global."""

    def __init__(self, url: str) -> None:
        self._url = url

    async def connect(self) -> AsyncConnection[DictRow]:
        return await AsyncConnection[DictRow].connect(
            self._url, autocommit=True, row_factory=dict_row
        )


async def apply_migrations(db: Database, directory: Path) -> list[str]:
    """Apply NNNN_*.sql files not yet applied, in order. Returns the names applied."""
    applied: list[str] = []
    async with await db.connect() as conn:
        await conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations (name text PRIMARY KEY)")
        done = {r["name"] async for r in await conn.execute("SELECT name FROM schema_migrations")}
        for path in sorted(directory.glob("[0-9][0-9][0-9][0-9]_*.sql")):
            if path.name not in done:
                async with conn.transaction():
                    await conn.execute(path.read_text().encode())
                    await conn.execute(
                        "INSERT INTO schema_migrations (name) VALUES (%s)", (path.name,)
                    )
                applied.append(path.name)
    return applied


class PgStepStore:
    def __init__(self, db: Database) -> None:
        self._db = db

    async def upsert(self, record: StepRecord) -> None:
        async with await self._db.connect() as conn:
            await conn.execute(
                """INSERT INTO step_records (step_id, run_id, user_id, agent, phase, skill, status,
                       blocker, input_versions, outputs, next_action, attempt)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                   ON CONFLICT (step_id) DO UPDATE SET status=EXCLUDED.status,
                       blocker=EXCLUDED.blocker, input_versions=EXCLUDED.input_versions,
                       outputs=EXCLUDED.outputs, next_action=EXCLUDED.next_action,
                       attempt=EXCLUDED.attempt, skill=EXCLUDED.skill""",
                (
                    record.step_id,
                    record.run_id,
                    record.user_id,
                    record.agent,
                    record.phase,
                    record.skill,
                    record.status.value,
                    record.blocker,
                    Jsonb(record.input_versions),
                    Jsonb(record.outputs),
                    record.next_action,
                    record.attempt,
                ),
            )

    async def list_for_run(self, user_id: str, run_id: str) -> list[StepRecord]:
        async with await self._db.connect() as conn:
            cur = await conn.execute(
                """SELECT step_id, run_id, user_id, agent, phase, skill, status, blocker,
                          input_versions, outputs, next_action, attempt
                   FROM step_records WHERE user_id=%s AND run_id=%s ORDER BY seq""",
                (user_id, run_id),
            )
            return [StepRecord.model_validate(r) for r in await cur.fetchall()]


class PgArtifactStore:
    def __init__(self, db: Database) -> None:
        self._db = db

    async def save(self, record: ArtifactRecord) -> None:
        async with await self._db.connect() as conn:
            await conn.execute(
                """INSERT INTO artifacts (artifact_id, version, kind, user_id, content,
                       content_hash, status, inputs) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
                   ON CONFLICT (artifact_id, version) DO NOTHING""",
                (
                    record.artifact_id,
                    record.version,
                    record.kind,
                    record.user_id,
                    record.content,
                    record.content_hash,
                    record.status,
                    Jsonb(record.inputs),
                ),
            )

    async def get(
        self, user_id: str, artifact_id: str, version: int | None = None
    ) -> ArtifactRecord | None:
        async with await self._db.connect() as conn:
            cur = await conn.execute(
                """SELECT * FROM artifacts WHERE user_id=%s AND artifact_id=%s
                   AND (%s::int IS NULL OR version=%s) ORDER BY version DESC LIMIT 1""",
                (user_id, artifact_id, version, version),
            )
            row = await cur.fetchone()
            return ArtifactRecord.model_validate(row) if row else None

    async def list_for_user(self, user_id: str) -> list[ArtifactRecord]:
        async with await self._db.connect() as conn:
            cur = await conn.execute("SELECT * FROM artifacts WHERE user_id=%s", (user_id,))
            return [ArtifactRecord.model_validate(r) for r in await cur.fetchall()]


class PgCheckpointStore:
    def __init__(self, db: Database) -> None:
        self._db = db

    async def save(self, record: CheckpointRecord) -> None:
        async with await self._db.connect() as conn:
            await conn.execute(
                """INSERT INTO run_checkpoints (run_id, user_id, next_index, state)
                   VALUES (%s,%s,%s,%s) ON CONFLICT (run_id) DO UPDATE
                   SET next_index=EXCLUDED.next_index, state=EXCLUDED.state""",
                (record.run_id, record.user_id, record.next_index, Jsonb(record.state)),
            )

    async def load(self, user_id: str, run_id: str) -> CheckpointRecord | None:
        async with await self._db.connect() as conn:
            cur = await conn.execute(
                "SELECT run_id, user_id, next_index, state FROM run_checkpoints "
                "WHERE user_id=%s AND run_id=%s",
                (user_id, run_id),
            )
            row = await cur.fetchone()
            return CheckpointRecord.model_validate(row) if row else None
