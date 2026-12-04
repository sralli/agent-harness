"""Value types: step status, typed missing values, purposes, profiles."""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field


class StepStatus(StrEnum):
    DONE = "done"
    RUNNING = "running"
    BLOCKED = "blocked"
    STALE = "stale"
    WAITING = "waiting"
    PARTIAL = "partial"
    FAILED = "failed"


class Purpose(StrEnum):
    ROUTE = "route"
    NEXT_ACTION = "next_action"
    EXTRACT_INVENTION = "extract_invention"
    TYPE_FINDING = "type_finding"
    VERIFY_RESULTS = "verify_results"
    SUMMARIZE = "summarize"
    REPORT = "report"  # the overview and follow-up questions of a finished run
    WRITE_CODE = "write_code"
    TOOL_CALL = "tool_call"  # tool mode: the next single tool call of a step, or finish


class ExecutionMode(StrEnum):
    """How a run does its work: skill code in the sandbox, or one tool call per model turn."""

    CODE = "code"
    TOOLS = "tools"


class CodeWriter(StrEnum):
    """Who writes the code of a skill step in code mode: the model, or the tested script."""

    MODEL = "model"
    SCRIPT = "script"


class CodeSource(StrEnum):
    """Where the code a step ran came from. `fallback` is the tested script after the model's
    code failed its checks."""

    MODEL = "model"
    SCRIPT = "script"
    FALLBACK = "fallback"


class Profile(StrEnum):
    OFFLINE = "offline"
    REPLAY = "replay"
    LIVE = "live"
    TEST = "test"


class ToolOutcome(StrEnum):
    """How one tool call ended. Anything but OK carries an error message."""

    OK = "ok"
    DENIED = "denied"
    FAILED = "failed"
    TIMEOUT = "timeout"
    UNKNOWN = "unknown"  # the call may or may not have happened (for example a lost reply)
    BUDGET_EXHAUSTED = "budget_exhausted"
    APPROVAL_REQUIRED = "approval_required"


class CodeRunStatus(StrEnum):
    OK = "ok"
    FAILED = "failed"
    LIMIT_EXCEEDED = "limit_exceeded"  # a budget ran out; `calls` holds what happened so far
    REJECTED = "rejected"  # the code was refused before it ran (forbidden import or call)


class RunStatus(StrEnum):
    RUNNING = "running"
    PAUSED = "paused"  # waiting for a person
    CRASHED = "crashed"  # found unfinished at boot; recovery resumes it
    STOPPED = "stopped"  # the person pressed Stop or closed the page; recovery leaves it alone
    DONE = "done"
    PARTIAL = "partial"  # the run ended with a partial result (a limit, or a gate that stopped it)
    BLOCKED = "blocked"  # the run ended at a gate that needs a person's decision
    FAILED = "failed"


class ArtifactStatus(StrEnum):
    CURRENT = "current"
    STALE = "stale"


class ApprovalStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    CANCELLED = "cancelled"


class SendStatus(StrEnum):
    INTENT = "intent"
    SENT = "sent"
    UNKNOWN = "unknown"  # shown to the person; never retried blindly


class FetchStatus(StrEnum):
    OK = "ok"
    FAILED = "failed"
    BLOCKED = "blocked"


class FindingKind(StrEnum):
    FACT = "fact"
    VENDOR_CLAIM = "vendor_claim"
    INFERENCE = "inference"
    UNKNOWN = "unknown"


class FieldStatus(StrEnum):
    COMPLETE = "complete"
    MISSING = "missing"
    NEEDS_COUNSEL = "needs_counsel"


class Readiness(StrEnum):
    DRAFT = "draft"
    NEEDS_COUNSEL = "needs_counsel"
    READY = "ready"


class EventKind(StrEnum):
    ARTIFACT_SAVED = "artifact.saved"
    ARTIFACT_STALE = "artifact.stale"
    CODE_STARTED = "code.started"
    CODE_FINISHED = "code.finished"
    CODE_FALLBACK = "code.fallback"
    SUBAGENT_STARTED = "subagent.started"
    SUBAGENT_FINISHED = "subagent.finished"
    RECOVERY_STARTED = "recovery.started"
    RECOVERY_FINISHED = "recovery.finished"
    TOOL_CALL = "tool.call"
    ROUTE_DECIDED = "route.decided"
    CONTEXT_COMPACTED = "context.compacted"


class ToolKind(StrEnum):
    READ = "read"
    SAFE_WRITE = "safe_write"
    PURE_HELPER = "pure_helper"
    REQUEST = "request"


class Frozen(BaseModel):
    """Base for immutable value models."""

    model_config = ConfigDict(frozen=True)


class EntityRef(Frozen):
    """A pointer to something that has no versions here: an invention, a fixture publication,
    a search result. Lineage only; nothing resolves it to an artifact record."""

    model_config = ConfigDict(
        frozen=True, extra="forbid"
    )  # so {"id", "version"} stays a VersionRef

    id: str


class VersionRef(Frozen):
    """A pointer to one version of an artifact or collection: `id@version`."""

    id: str
    version: int

    def __str__(self) -> str:
        return f"{self.id}@{self.version}"


class Known[T](Frozen):
    kind: Literal["known"] = "known"
    value: T


class Unknown(Frozen):
    """The value is not in the evidence. Never aggregate it as zero."""

    kind: Literal["unknown"] = "unknown"
    reason: str = ""


class Unverified(Frozen):
    """The value was claimed but could not be checked (for example a failed fetch)."""

    kind: Literal["unverified"] = "unverified"
    reason: str = ""


type Maybe[T] = Annotated[Known[T] | Unknown | Unverified, Field(discriminator="kind")]
