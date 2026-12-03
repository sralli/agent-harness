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
    WRITE_CODE = "write_code"


class Profile(StrEnum):
    OFFLINE = "offline"
    REPLAY = "replay"
    LIVE = "live"
    TEST = "test"


class ToolKind(StrEnum):
    READ = "read"
    SAFE_WRITE = "safe_write"
    PURE_HELPER = "pure_helper"
    REQUEST = "request"


class Frozen(BaseModel):
    """Base for immutable value models."""

    model_config = ConfigDict(frozen=True)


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
