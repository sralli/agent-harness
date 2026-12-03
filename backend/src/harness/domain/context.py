"""StepContext: passed explicitly everywhere; nothing reads globals."""

from __future__ import annotations

from harness.domain.types import Frozen, Profile


class StepContext(Frozen):
    user_id: str
    run_id: str
    step_id: str
    agent: str
    attempt: int = 1
    profile: Profile = Profile.OFFLINE
