"""Package-local records for sub-agent checks."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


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
    excerpt_id: str | None
    status: ClaimStatus


class SubtaskOutcome(BaseModel):
    subtask_id: str
    status: str  # "done" | "failed"
    summary: str | None = None  # None when failed
    claims: list[VerifiedClaim] = Field(default_factory=lambda: [])
    error: str | None = None


class MergedChecks(BaseModel):
    outcomes: list[SubtaskOutcome]  # sorted by subtask_id
