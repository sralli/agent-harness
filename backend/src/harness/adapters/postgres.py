"""Postgres adapters for the stores (one class per port) and the migration runner."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import Any, Literal
from uuid import UUID

from psycopg import AsyncConnection, sql
from psycopg.rows import DictRow, dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel

from harness.domain.errors import ApprovalMismatch, NotFound
from harness.domain.records import (
    ApprovalRecord,
    ArtifactRecord,
    CheckpointRecord,
    CodeRunRecord,
    CollectionVersionRecord,
    ExcerptRecord,
    FindingRecord,
    ModelActivity,
    ModelCallRecord,
    RunRecord,
    SendRecord,
    SourceRecord,
    StepRecord,
    SubtaskRecord,
    ToolCallRecord,
)
from harness.domain.types import (
    ApprovalStatus,
    ArtifactStatus,
    RunStatus,
    SendStatus,
    VersionRef,
)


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


# --- helpers: records map one to one onto table columns ---------------------------------------

type Conflict = Literal["nothing", "replace"]


def _params(record: BaseModel, skip: Sequence[str] = ()) -> dict[str, Any]:  # Any: SQL parameters
    """Record fields as SQL parameters: JSON-ready values, lists and dicts as jsonb."""
    data = record.model_dump(mode="json", exclude=set(skip))
    return {k: Jsonb(v) if isinstance(v, dict | list) else v for k, v in data.items()}


class _Table:
    """Shared insert and select for one table. `key` is the unique key, used for `replace`."""

    def __init__(self, db: Database, table: str, key: Sequence[str]) -> None:
        self._db = db
        self._table = sql.Identifier(table)
        self._key = key

    async def put(
        self,
        record: BaseModel,
        conflict: Conflict,
        skip: Sequence[str] = (),
        same_user_only: bool = False,
    ) -> bool:
        """Insert. Returns False when `conflict` is 'nothing' and the key already existed.

        With `same_user_only`, a 'replace' leaves a row owned by another user untouched."""
        params = _params(record, skip)
        cols = [sql.Identifier(c) for c in params]
        holders = [sql.Placeholder(c) for c in params]
        keys = [sql.Identifier(c) for c in self._key]
        if conflict == "nothing":
            tail = sql.SQL("ON CONFLICT ({}) DO NOTHING").format(sql.SQL(", ").join(keys))
        else:
            sets = [
                sql.SQL("{0} = EXCLUDED.{0}").format(sql.Identifier(c))
                for c in params
                if c not in self._key
            ]
            tail = sql.SQL("ON CONFLICT ({}) DO UPDATE SET {}").format(
                sql.SQL(", ").join(keys), sql.SQL(", ").join(sets)
            )
            if same_user_only:
                tail += sql.SQL(" WHERE {}.user_id = EXCLUDED.user_id").format(self._table)
        query = sql.SQL("INSERT INTO {} ({}) VALUES ({}) {}").format(
            self._table, sql.SQL(", ").join(cols), sql.SQL(", ").join(holders), tail
        )
        async with await self._db.connect() as conn:
            cur = await conn.execute(query, params)
            return cur.rowcount == 1

    async def rows(self, where: str, params: dict[str, Any], order: str = "") -> list[DictRow]:
        # `where` and `order` are fixed strings written in this module, never user input.
        query = sql.SQL("SELECT * FROM {} WHERE ").format(self._table) + sql.SQL(where)  # pyright: ignore[reportArgumentType]
        if order:
            query += sql.SQL(" ORDER BY ") + sql.SQL(order)  # pyright: ignore[reportArgumentType]
        async with await self._db.connect() as conn:
            cur = await conn.execute(query, params)
            return await cur.fetchall()

    async def exec(self, statement: str, params: dict[str, Any]) -> list[DictRow]:
        # `statement` is a fixed string written in this module, with {t} for the table name.
        query = sql.SQL(statement.replace("{t}", "{}")).format(self._table)  # pyright: ignore[reportArgumentType]
        async with await self._db.connect() as conn:
            cur = await conn.execute(query, params)
            return await cur.fetchall() if cur.description else []


class PgRunStore:
    def __init__(self, db: Database) -> None:
        self._t = _Table(db, "runs", ["run_id"])

    async def put(self, record: RunRecord) -> None:
        await self._t.put(record, "nothing")

    async def get(self, user_id: UUID, run_id: str) -> RunRecord | None:
        rows = await self._t.rows("user_id=%(u)s AND run_id=%(r)s", {"u": user_id, "r": run_id})
        return RunRecord.model_validate(rows[0]) if rows else None

    async def set_status(self, user_id: UUID, run_id: str, status: RunStatus, at: datetime) -> None:
        done = await self._t.exec(
            "UPDATE {t} SET status=%(s)s, updated_at=%(a)s WHERE user_id=%(u)s AND run_id=%(r)s"
            " RETURNING run_id",
            {"s": status.value, "a": at, "u": user_id, "r": run_id},
        )
        if not done:
            raise NotFound(f"run {run_id}")

    async def list_for_thread(self, user_id: UUID, thread_id: str) -> list[RunRecord]:
        rows = await self._t.rows(
            "user_id=%(u)s AND thread_id=%(t)s", {"u": user_id, "t": thread_id}, "created_at"
        )
        return [RunRecord.model_validate(r) for r in rows]

    async def list_for_user(self, user_id: UUID) -> list[RunRecord]:
        rows = await self._t.rows("user_id=%(u)s", {"u": user_id}, "created_at")
        return [RunRecord.model_validate(r) for r in rows]

    async def list_all(self) -> list[RunRecord]:
        rows = await self._t.rows("TRUE", {}, "created_at")
        return [RunRecord.model_validate(r) for r in rows]

    async def list_unfinished(self) -> list[RunRecord]:
        rows = await self._t.rows("status IN ('running','crashed')", {}, "created_at")
        return [RunRecord.model_validate(r) for r in rows]


class PgStepStore:
    def __init__(self, db: Database) -> None:
        self._t = _Table(db, "step_records", ["seq"])

    async def append(self, record: StepRecord) -> StepRecord:
        rows = await self._t.exec(
            "INSERT INTO {t} (step_id, run_id, thread_id, user_id, agent, phase, skill, status,"
            " blocker, input_versions, outputs, next_action, attempt, started_at, finished_at,"
            " code_hash, parent_step_id, subtask_id, mode) VALUES (%(step_id)s, %(run_id)s,"
            " %(thread_id)s, %(user_id)s, %(agent)s, %(phase)s, %(skill)s, %(status)s,"
            " %(blocker)s, %(input_versions)s, %(outputs)s, %(next_action)s, %(attempt)s,"
            " %(started_at)s, %(finished_at)s, %(code_hash)s, %(parent_step_id)s,"
            " %(subtask_id)s, %(mode)s) RETURNING seq",
            _params(record, ["seq"]),
        )
        return record.model_copy(update={"seq": rows[0]["seq"]})

    async def list_for_run(self, user_id: UUID, run_id: str) -> list[StepRecord]:
        rows = await self._t.exec(
            "SELECT DISTINCT ON (step_id) * FROM {t} WHERE user_id=%(u)s AND run_id=%(r)s"
            " ORDER BY step_id, seq DESC",
            {"u": user_id, "r": run_id},
        )
        # Order steps by when each first appeared.
        first = await self._t.exec(
            "SELECT step_id, min(seq) AS first FROM {t} WHERE user_id=%(u)s AND run_id=%(r)s"
            " GROUP BY step_id",
            {"u": user_id, "r": run_id},
        )
        order = {r["step_id"]: r["first"] for r in first}
        return [
            StepRecord.model_validate(r) for r in sorted(rows, key=lambda r: order[r["step_id"]])
        ]

    async def history(self, user_id: UUID, step_id: str) -> list[StepRecord]:
        rows = await self._t.rows(
            "user_id=%(u)s AND step_id=%(s)s", {"u": user_id, "s": step_id}, "seq"
        )
        return [StepRecord.model_validate(r) for r in rows]


class PgCodeRunStore:
    def __init__(self, db: Database) -> None:
        self._t = _Table(db, "code_runs", ["step_id", "code_hash", "attempt_n"])

    async def save(self, record: CodeRunRecord) -> None:
        await self._t.put(record, "replace")

    async def get(self, user_id: UUID, step_id: str, code_hash: str) -> CodeRunRecord | None:
        rows = await self._t.rows(
            "user_id=%(u)s AND step_id=%(s)s AND code_hash=%(h)s",
            {"u": user_id, "s": step_id, "h": code_hash},
            "attempt_n DESC",
        )
        return CodeRunRecord.model_validate(rows[0]) if rows else None


class PgToolCallLog:
    def __init__(self, db: Database) -> None:
        self._t = _Table(db, "tool_calls", ["call_key"])

    async def put(self, record: ToolCallRecord) -> None:
        await self._t.put(record, "nothing")

    async def get(self, user_id: UUID, call_key: str) -> ToolCallRecord | None:
        rows = await self._t.rows("user_id=%(u)s AND call_key=%(k)s", {"u": user_id, "k": call_key})
        return ToolCallRecord.model_validate(rows[0]) if rows else None

    async def list_for_run(self, user_id: UUID, run_id: str) -> list[ToolCallRecord]:
        rows = await self._t.rows(
            "user_id=%(u)s AND run_id=%(r)s", {"u": user_id, "r": run_id}, "created_at, call_key"
        )
        return [ToolCallRecord.model_validate(r) for r in rows]


class PgModelCallStore:
    def __init__(self, db: Database) -> None:
        self._t = _Table(db, "model_calls", ["call_key"])

    async def put(self, record: ModelCallRecord) -> None:
        await self._t.put(record, "nothing")

    async def get(self, user_id: UUID, call_key: str) -> ModelCallRecord | None:
        rows = await self._t.rows("user_id=%(u)s AND call_key=%(k)s", {"u": user_id, "k": call_key})
        return ModelCallRecord.model_validate(rows[0]) if rows else None

    async def activity(self, user_id: UUID, run_id: str, step_id: str) -> ModelActivity:
        rows = await self._t.exec(
            "SELECT count(*) AS calls, max(created_at) AS last_at FROM {t}"
            " WHERE user_id=%(u)s AND run_id=%(r)s AND step_id=%(s)s",
            {"u": user_id, "r": run_id, "s": step_id},
        )
        return ModelActivity(calls=rows[0]["calls"], last_at=rows[0]["last_at"])


class PgArtifactStore:
    def __init__(self, db: Database) -> None:
        self._t = _Table(db, "artifacts", ["artifact_id", "version"])

    async def save(self, record: ArtifactRecord) -> None:
        await self._t.put(record, "nothing")

    async def get(
        self, user_id: UUID, artifact_id: str, version: int | None = None
    ) -> ArtifactRecord | None:
        rows = await self._t.rows(
            "user_id=%(u)s AND artifact_id=%(a)s AND (%(v)s::int IS NULL OR version=%(v)s)",
            {"u": user_id, "a": artifact_id, "v": version},
            "version DESC LIMIT 1",
        )
        return ArtifactRecord.model_validate(rows[0]) if rows else None

    async def list_for_user(self, user_id: UUID) -> list[ArtifactRecord]:
        rows = await self._t.rows("user_id=%(u)s", {"u": user_id}, "created_at, artifact_id")
        return [ArtifactRecord.model_validate(r) for r in rows]

    async def dependents(self, user_id: UUID, ref: VersionRef) -> list[ArtifactRecord]:
        rows = await self._t.rows(
            "user_id=%(u)s AND inputs @> %(ref)s",
            {"u": user_id, "ref": Jsonb([ref.model_dump()])},
            "created_at, artifact_id",
        )
        return [ArtifactRecord.model_validate(r) for r in rows]

    async def mark_stale(self, user_id: UUID, ref: VersionRef, reason: str) -> None:
        done = await self._t.exec(
            "UPDATE {t} SET status=%(s)s, stale_reason=%(why)s WHERE user_id=%(u)s"
            " AND artifact_id=%(a)s AND version=%(v)s RETURNING artifact_id",
            {
                "s": ArtifactStatus.STALE.value,
                "why": reason,
                "u": user_id,
                "a": ref.id,
                "v": ref.version,
            },
        )
        if not done:
            raise NotFound(f"artifact {ref}")


class PgCollectionVersionStore:
    def __init__(self, db: Database) -> None:
        self._t = _Table(db, "collection_versions", ["collection", "version"])

    async def put(self, record: CollectionVersionRecord) -> None:
        await self._t.put(record, "nothing")

    async def latest(self, collection: str) -> CollectionVersionRecord | None:
        rows = await self._t.rows("collection=%(c)s", {"c": collection}, "version DESC LIMIT 1")
        return CollectionVersionRecord.model_validate(rows[0]) if rows else None


class PgSubtaskStore:
    def __init__(self, db: Database) -> None:
        self._t = _Table(db, "subtasks", ["subtask_id"])

    async def save(self, record: SubtaskRecord) -> None:
        await self._t.put(record, "replace")

    async def get(self, user_id: UUID, subtask_id: str) -> SubtaskRecord | None:
        rows = await self._t.rows(
            "user_id=%(u)s AND subtask_id=%(s)s", {"u": user_id, "s": subtask_id}
        )
        return SubtaskRecord.model_validate(rows[0]) if rows else None

    async def list_for_run(self, user_id: UUID, run_id: str) -> list[SubtaskRecord]:
        rows = await self._t.rows(
            "user_id=%(u)s AND run_id=%(r)s", {"u": user_id, "r": run_id}, "created_at, subtask_id"
        )
        return [SubtaskRecord.model_validate(r) for r in rows]


class PgApprovalStore:
    def __init__(self, db: Database) -> None:
        self._t = _Table(db, "approvals", ["approval_id"])

    async def put(self, record: ApprovalRecord) -> None:
        await self._t.put(record, "replace")

    async def get(self, user_id: UUID, approval_id: str) -> ApprovalRecord | None:
        rows = await self._t.rows(
            "user_id=%(u)s AND approval_id=%(a)s", {"u": user_id, "a": approval_id}
        )
        return ApprovalRecord.model_validate(rows[0]) if rows else None

    async def decide(
        self,
        user_id: UUID,
        approval_id: str,
        fingerprint: str,
        status: ApprovalStatus,
        decided_by: str,
        decided_at: datetime,
        edited_args: dict[str, object] | None,
    ) -> ApprovalRecord:
        rows = await self._t.exec(
            "UPDATE {t} SET status=%(s)s, decided_by=%(by)s, decided_at=%(at)s,"
            " edited_args=%(e)s WHERE user_id=%(u)s AND approval_id=%(a)s AND status='pending'"
            " AND fingerprint=%(f)s RETURNING *",
            {
                "s": status.value,
                "by": decided_by,
                "at": decided_at,
                "e": None if edited_args is None else Jsonb(edited_args),
                "u": user_id,
                "a": approval_id,
                "f": fingerprint,
            },
        )
        if rows:
            return ApprovalRecord.model_validate(rows[0])
        if await self.get(user_id, approval_id) is None:
            raise NotFound(f"approval {approval_id}")
        raise ApprovalMismatch(f"approval {approval_id} is not pending with that fingerprint")

    async def list_pending(self, user_id: UUID, thread_id: str | None) -> list[ApprovalRecord]:
        rows = await self._t.rows(
            "user_id=%(u)s AND status='pending' AND (%(t)s::text IS NULL OR thread_id=%(t)s)",
            {"u": user_id, "t": thread_id},
            "requested_at, approval_id",
        )
        return [ApprovalRecord.model_validate(r) for r in rows]

    async def list_for_packet(
        self, user_id: UUID, packet_id: str, packet_version: int
    ) -> list[ApprovalRecord]:
        rows = await self._t.rows(
            "user_id=%(u)s AND packet_id=%(p)s AND packet_version=%(v)s",
            {"u": user_id, "p": packet_id, "v": packet_version},
            "requested_at, approval_id",
        )
        return [ApprovalRecord.model_validate(r) for r in rows]

    async def cancel_for_packet(
        self, user_id: UUID, packet_id: str, packet_version: int
    ) -> list[str]:
        rows = await self._t.exec(
            "UPDATE {t} SET status='cancelled' WHERE user_id=%(u)s AND status='pending'"
            " AND packet_id=%(p)s AND packet_version=%(v)s RETURNING approval_id",
            {"u": user_id, "p": packet_id, "v": packet_version},
        )
        return [r["approval_id"] for r in rows]


class PgSendLedger:
    def __init__(self, db: Database) -> None:
        self._t = _Table(db, "send_records", ["send_key"])

    async def record_intent(self, record: SendRecord) -> bool:
        return await self._t.put(record, "nothing")

    async def mark(
        self,
        user_id: UUID,
        send_key: str,
        status: SendStatus,
        delivery_id: str | None,
        at: datetime,
    ) -> None:
        done = await self._t.exec(
            "UPDATE {t} SET status=%(s)s, delivery_id=%(d)s, updated_at=%(a)s"
            " WHERE user_id=%(u)s AND send_key=%(k)s RETURNING send_key",
            {"s": status.value, "d": delivery_id, "a": at, "u": user_id, "k": send_key},
        )
        if not done:
            raise NotFound(f"send {send_key}")

    async def get(self, user_id: UUID, send_key: str) -> SendRecord | None:
        rows = await self._t.rows("user_id=%(u)s AND send_key=%(k)s", {"u": user_id, "k": send_key})
        return SendRecord.model_validate(rows[0]) if rows else None

    async def list_by_status(self, status: SendStatus) -> list[SendRecord]:
        rows = await self._t.rows("status=%(s)s", {"s": status.value}, "created_at, send_key")
        return [SendRecord.model_validate(r) for r in rows]


class PgCheckpointStore:
    """Thin path only, removed in WP12."""

    def __init__(self, db: Database) -> None:
        self._t = _Table(db, "run_checkpoints", ["run_id"])

    async def save(self, record: CheckpointRecord) -> None:
        await self._t.put(record, "replace")

    async def load(self, user_id: UUID, run_id: str) -> CheckpointRecord | None:
        rows = await self._t.rows("user_id=%(u)s AND run_id=%(r)s", {"u": user_id, "r": run_id})
        return CheckpointRecord.model_validate(rows[0]) if rows else None


class PgEvidenceStore:
    """Sources, excerpts and findings. Every read filters by user_id."""

    def __init__(self, db: Database) -> None:
        self._sources = _Table(db, "sources", ["user_id", "source_id"])
        self._excerpts = _Table(db, "excerpts", ["excerpt_id"])
        self._findings = _Table(db, "findings", ["finding_id"])

    async def put_source(self, record: SourceRecord) -> None:
        await self._sources.put(record, "nothing")

    async def get_source(self, user_id: UUID, source_id: str) -> SourceRecord | None:
        rows = await self._sources.rows(
            "user_id=%(u)s AND source_id=%(s)s", {"u": user_id, "s": source_id}
        )
        return SourceRecord.model_validate(rows[0]) if rows else None

    async def list_sources(self, user_id: UUID) -> list[SourceRecord]:
        rows = await self._sources.rows("user_id=%(u)s", {"u": user_id}, "source_id")
        return [SourceRecord.model_validate(r) for r in rows]

    async def put_excerpt(self, record: ExcerptRecord) -> None:
        await self._excerpts.put(record, "nothing")

    async def get_excerpt(self, user_id: UUID, excerpt_id: str) -> ExcerptRecord | None:
        rows = await self._excerpts.rows(
            "user_id=%(u)s AND excerpt_id=%(e)s", {"u": user_id, "e": excerpt_id}
        )
        return ExcerptRecord.model_validate(rows[0]) if rows else None

    async def list_excerpts(self, user_id: UUID, source_id: str) -> list[ExcerptRecord]:
        rows = await self._excerpts.rows(
            "user_id=%(u)s AND source_id=%(s)s", {"u": user_id, "s": source_id}, "excerpt_id"
        )
        return [ExcerptRecord.model_validate(r) for r in rows]

    async def put_finding(self, record: FindingRecord) -> None:
        await self._findings.put(record, "nothing")

    async def get_finding(self, user_id: UUID, finding_id: str) -> FindingRecord | None:
        rows = await self._findings.rows(
            "user_id=%(u)s AND finding_id=%(f)s", {"u": user_id, "f": finding_id}
        )
        return FindingRecord.model_validate(rows[0]) if rows else None

    async def list_findings(self, user_id: UUID) -> list[FindingRecord]:
        rows = await self._findings.rows("user_id=%(u)s", {"u": user_id}, "finding_id")
        return [FindingRecord.model_validate(r) for r in rows]

    async def replace_finding(self, record: FindingRecord) -> None:
        await self._findings.put(record, "replace", same_user_only=True)
