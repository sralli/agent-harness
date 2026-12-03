"""Pure rules that join an agent manifest and a skill: the index, the tool view, the version."""

from __future__ import annotations

from collections.abc import Iterable

from harness.domain.errors import PermissionDenied
from harness.domain.results import Skill, SkillSummary
from harness.domain.types import Frozen
from harness.ports import AgentRegistry, SkillsPort


def effective_tools(agent_tools: Iterable[str], skill_tools: Iterable[str]) -> tuple[str, ...]:
    """Agent tools intersected with skill tools, in the skill's order, no repeats."""
    allowed = set(agent_tools)
    seen: dict[str, None] = {}
    for tool in skill_tools:
        if tool in allowed:
            seen.setdefault(tool)
    return tuple(seen)


def render_skill_index(index: Iterable[SkillSummary]) -> str:
    """One line per skill for the model's prompt: `- name@version: description`."""
    return "\n".join(f"- {s.name}@{s.version}: {s.description}" for s in index)


class ResolvedSkill(Frozen):
    """A skill ready to run for one agent. `ref` is what the StepRecord stores."""

    skill: Skill
    allowed_tools: tuple[str, ...]  # pass as the run's tool view
    refused_tools: tuple[str, ...]  # asked for by the skill, not held by the agent

    @property
    def ref(self) -> str:
        return self.skill.ref


class SkillResolver:
    def __init__(self, agents: AgentRegistry, skills: SkillsPort) -> None:
        self._agents = agents
        self._skills = skills

    def index_for(self, agent: str) -> list[SkillSummary]:
        return self._skills.index(agent)

    def resolve(self, agent: str, skill_name: str) -> ResolvedSkill:
        """Raises NotFound (unknown agent or skill) or PermissionDenied (not this agent's skill)."""
        manifest = self._agents.get(agent)
        if skill_name not in manifest.skills:
            raise PermissionDenied(f"agent {agent} does not use skill {skill_name}")
        skill = self._skills.load(skill_name)
        allowed = effective_tools(manifest.tools, skill.tools)
        refused = tuple(t for t in dict.fromkeys(skill.tools) if t not in allowed)
        return ResolvedSkill(skill=skill, allowed_tools=allowed, refused_tools=refused)
