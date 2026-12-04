"""Shared test helpers: fixed people, a context factory and record builders."""

from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from harness.adapters.plugins.agents import YamlAgentRegistry
from harness.domain.context import StepContext

ALICE = UUID("00000000-0000-4000-8000-00000000000a")
BOB = UUID("00000000-0000-4000-8000-00000000000b")
T0 = datetime(2026, 1, 1, tzinfo=UTC)


def make_ctx(user: UUID = ALICE, agent: str = "research", **over: object) -> StepContext:
    base: dict[str, object] = {
        "user_id": user,
        "run_id": "r1",
        "thread_id": "t1",
        "step_id": "r1-s0",
        "agent": agent,
        "phase": "work",
    }
    return StepContext.model_validate(base | over)


def app_agents() -> YamlAgentRegistry:
    """The agents the app ships, as the app loads them: the tool door's one permission source."""
    root = Path(__file__).resolve().parents[1]
    return YamlAgentRegistry(root / "agents", root / "skills")
