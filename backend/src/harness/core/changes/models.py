"""Value types for the change tracker."""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import Field

from harness.domain.types import Frozen, VersionRef


class MemberChange(Frozen):
    member_id: str
    kind: Literal["added", "changed", "removed"]


class CollectionDelta(Frozen):
    """What differs between two versions of one fixture collection, new members included."""

    collection: str
    old: VersionRef
    new: VersionRef
    changes: list[MemberChange]


class ImpactedInput(Frozen):
    """One input that a change touches. Work that lists `input_id` among its inputs is stale.

    `counsel_question` is set when the change also needs a person to decide something (for
    example an outside contributor): the work is then blocked, not only stale.
    """

    input_id: str
    reason: str
    counsel_question: str | None = None


class StaleWork(Frozen):
    user_id: UUID
    artifacts: list[VersionRef]
    blocked: list[VersionRef] = Field(default_factory=lambda: [])
    cancelled_approvals: list[str] = Field(default_factory=lambda: [])
    rechecks: dict[str, str] = Field(default_factory=lambda: {})  # thread_id -> recheck run_id
    recheck_failures: dict[str, str] = Field(default_factory=lambda: {})  # thread_id -> why


class ChangeOutcome(Frozen):
    delta: CollectionDelta
    work: list[StaleWork]
