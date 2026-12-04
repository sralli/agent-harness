"""StepContext: passed explicitly everywhere; nothing reads globals."""

from __future__ import annotations

from uuid import UUID

from harness.domain.types import EntityRef, Frozen, Profile, VersionRef


class CallSite(Frozen):
    """Where in a code run an SDK call came from. Part of the tool call key."""

    code_hash: str
    position: int


class StepContext(Frozen):
    """Everything a port needs to know about who is acting, where, and with what rights.

    `attempt` counts deliberate retries only. A rerun after a crash keeps the same attempt, so
    its model and tool call keys match and recorded answers are reused.
    """

    user_id: UUID
    run_id: str
    thread_id: str
    step_id: str
    agent: str
    phase: str
    attempt: int = 1
    profile: Profile = Profile.OFFLINE
    call_site: CallSite | None = None  # None: not inside a code run
    parent_step_id: str | None = None  # None: a top-level step
    subtask_id: str | None = None  # None: not a sub-agent step
    # Tool view, enforced by the door. read_only blocks every tool that is not READ or PURE_HELPER.
    # allowed_tools narrows the agent's tools for this step; None means the agent's full set.
    read_only: bool = False
    allowed_tools: tuple[str, ...] | None = None
    # Lineage recorded at the door for model-written code. The step runner sets `auto_lineage`;
    # the door then fills `lineage` on a save with what that code run read, so a save without
    # `inputs` is still traceable. Both stay at their defaults for scripts and tool turns.
    auto_lineage: bool = False
    lineage: tuple[VersionRef | EntityRef, ...] = ()
