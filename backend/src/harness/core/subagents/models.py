"""Package-local records for sub-agent checks."""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from harness.domain.types import Maybe


class ClaimStatus(StrEnum):
    VERIFIED = "verified"
    UNVERIFIED = "unverified"


class Claim(BaseModel):
    """One statement a worker makes, with the excerpt it rests on."""

    model_config = ConfigDict(extra="forbid")

    text: str
    excerpt_id: str | None = None
    quote: str | None = None


class CheckResult(BaseModel):
    """What a worker may return. `extra="forbid"`: a worker cannot smuggle in a send request or
    a question for the user, because no such field exists."""

    model_config = ConfigDict(extra="forbid")

    summary: str
    claims: list[Claim] = Field(default_factory=lambda: [])


class VerifiedClaim(BaseModel):
    text: str
    excerpt: Maybe[str]  # Unknown when the worker cited no excerpt
    status: ClaimStatus


class OutcomeStatus(StrEnum):
    DONE = "done"
    FAILED = "failed"
    SKIPPED = "skipped"


class DoneOutcome(BaseModel):
    subtask_id: str
    status: Literal[OutcomeStatus.DONE] = OutcomeStatus.DONE
    summary: str
    claims: list[VerifiedClaim] = Field(default_factory=lambda: [])


class FailedOutcome(BaseModel):
    subtask_id: str
    status: Literal[OutcomeStatus.FAILED] = OutcomeStatus.FAILED
    error: str


class SkippedOutcome(BaseModel):
    """A brief beyond the four-check limit. It did not run, and the record says so."""

    subtask_id: str
    status: Literal[OutcomeStatus.SKIPPED] = OutcomeStatus.SKIPPED
    reason: str


type SubtaskOutcome = Annotated[
    DoneOutcome | FailedOutcome | SkippedOutcome, Field(discriminator="status")
]
OUTCOME: TypeAdapter[SubtaskOutcome] = TypeAdapter(SubtaskOutcome)


class MergedChecks(BaseModel):
    outcomes: list[SubtaskOutcome]  # sorted by subtask_id
