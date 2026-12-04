"""AgentRegistry that reads `agents/<name>/agent.yaml` and the folder's SKILL.md."""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel, ConfigDict, ValidationError

from harness.adapters.plugins.frontmatter import read_yaml
from harness.domain.errors import ManifestInvalid, NotFound
from harness.domain.loop import AgentManifest, PhaseSpec
from harness.domain.results import Limits
from harness.domain.tools import CATALOG


class LimitsFile(BaseModel):
    """The limits block of agent.yaml. Every field is required: no silent defaults."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    cpu_seconds: int
    memory_mb: int
    wall_seconds: float
    max_sdk_calls: int


class AgentFile(BaseModel):
    """Shape of agent.yaml. Unknown keys are rejected so typos fail loudly."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str
    description: str
    phases: list[PhaseSpec]
    tools: list[str]
    skills: list[str]
    limits: LimitsFile
    tool_mode_limits: LimitsFile | None = None  # tool mode makes one model call per tool call
    can: list[str] = []  # noqa: RUF012  # 3 to 5 short things the agent does (welcome card)
    examples: list[str] = []  # noqa: RUF012  # 2 or 3 example requests (welcome card)


class YamlAgentRegistry:
    def __init__(self, agents_root: Path, skills_root: Path) -> None:
        self._agents_root = agents_root
        self._skills_root = skills_root
        self._agents: dict[str, AgentManifest] = {}
        self.reload()

    def names(self) -> list[str]:
        return sorted(self._agents)

    def get(self, name: str) -> AgentManifest:
        try:
            return self._agents[name]
        except KeyError:
            raise NotFound(f"agent {name}") from None

    def reload(self) -> None:
        """Read every agent folder. Any bad folder raises and the old set stays loaded."""
        loaded: dict[str, AgentManifest] = {}
        if self._agents_root.is_dir():
            for folder in sorted(p for p in self._agents_root.iterdir() if p.is_dir()):
                if (folder / "agent.yaml").exists():
                    loaded[folder.name] = self._load(folder)
        self._agents = loaded

    def _load(self, folder: Path) -> AgentManifest:
        path = folder / "agent.yaml"
        try:
            raw = AgentFile.model_validate(read_yaml(path))
        except ValidationError as exc:
            raise ManifestInvalid(f"{path}: {exc.error_count()} problem(s): {exc}") from exc
        if raw.name != folder.name:
            raise ManifestInvalid(f"{path}: name {raw.name!r} must match folder {folder.name!r}")
        unknown = [t for t in raw.tools if t not in CATALOG]
        if unknown:
            raise ManifestInvalid(f"{path}: unknown tools {unknown}")
        unlisted = sorted({s for p in raw.phases for s in p.skills} - set(raw.skills))
        if unlisted:
            raise ManifestInvalid(f"{path}: phase skills {unlisted} are not in the skills list")
        missing = [s for s in raw.skills if not (self._skills_root / s / "SKILL.md").is_file()]
        if missing:
            raise ManifestInvalid(f"{path}: skills not found {missing}")
        instructions = folder / "SKILL.md"
        if not instructions.is_file():
            raise ManifestInvalid(f"{instructions}: file is missing")
        return AgentManifest(
            name=raw.name,
            purpose=raw.description,
            instructions=instructions.read_text().strip(),
            phases=raw.phases,
            tools=raw.tools,
            skills=raw.skills,
            limits=Limits(**raw.limits.model_dump()),
            tool_limits=Limits(**raw.tool_mode_limits.model_dump())
            if raw.tool_mode_limits
            else None,
            can=raw.can,
            examples=raw.examples,
        )
