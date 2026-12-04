"""Loop state and results. State is plain JSON so LangGraph can checkpoint it."""

from __future__ import annotations

from enum import StrEnum
from typing import Any, TypedDict

from harness.domain.types import Frozen

MAX_MODEL_TURNS = 30  # architecture: agent limits
MAX_RETRIES = 2
MAX_CODE_ATTEMPTS = 3  # code mode: the model's tries at one step's code before the script runs
STEP_SECONDS = 30.0


class Outcome(StrEnum):
    RUNNING = "running"
    DONE = "done"
    PARTIAL = "partial"
    BLOCKED = "blocked"
    CLARIFY = "clarify"  # the router asked a question as its reply; the turn ended


class LoopUpdate(TypedDict, total=False):
    """What a node may change. Every key is optional."""

    agent: str
    phase_index: int
    step_n: int
    model_turns: int
    tool_calls: int
    retries: int
    done_skills: list[str]  # skills that finished in the current phase
    spawned: bool
    refs: list[str]  # every "artifact_id@version" this run produced
    outcome: str  # an Outcome value
    reason: str
    gate: str  # the gate function that ended the run, when a gate did
    stop: str  # a reason to end the run partial; the turn closes the run with it
    qa: list[dict[str, str]]  # question and answer pairs, oldest first
    waiting_step: str  # step_id of the WAITING step for the pending question
    pending: dict[str, Any] | None  # Any: question + options JSON
    answers: list[str]
    approval_queue: list[dict[str, Any]]  # Any: JSON; more approvals raised by the same step
    history: list[dict[str, str]]  # earlier conversation turns ({role, text}), oldest first


class _Identity(TypedDict):
    user_id: str
    thread_id: str
    run_id: str
    message: str


class LoopState(_Identity, LoopUpdate):
    """The checkpointed state: who and what are always present, the rest fills in."""


class PendingApproval(Frozen):
    """The approval a paused run waits on: what a decision must quote."""

    approval_id: str
    fingerprint: str
    packet: str


class LoopResult(Frozen):
    """How a start or resume ended. `paused` means a question is waiting for the user."""

    status: str  # "paused" or an Outcome value
    reason: str = ""
    question: str | None = None
    options: list[str] = []  # noqa: RUF012  # frozen pydantic copies defaults
    approval: PendingApproval | None = None  # set when the pause is an approval decision
    agent: str | None = None
    gate: str | None = None  # the gate that blocked or parted the run, else None
    refs: list[str] = []  # noqa: RUF012
    request: str = ""  # the person's message that started the run
