"""SkillsPort over `skills/<name>/SKILL.md` plus `scripts/`; the agent manifest picks the index."""

from __future__ import annotations

from pathlib import Path
from typing import Literal, cast

from pydantic import BaseModel, ConfigDict, ValidationError

from harness.adapters.plugins.frontmatter import split_front_matter
from harness.domain.errors import ManifestInvalid, NotFound
from harness.domain.results import OutputContract, Skill, SkillSummary
from harness.domain.tools import CATALOG
from harness.ports import AgentRegistry

SKILL_INPUTS = ("request", "answers")


class SkillFront(BaseModel):
    """Front matter of SKILL.md: name, description, version, tools, inputs, outputs."""

    model_config = ConfigDict(extra="ignore", frozen=True)  # other Agent Skills keys are allowed

    name: str
    description: str
    version: str
    tools: list[str] = []
    inputs: list[str] = []
    outputs: list[OutputContract] = []
    code: Literal["model", "script"] = "model"


class PluginSkills:
    def __init__(self, root: Path, agents: AgentRegistry) -> None:
        self._root = root
        self._agents = agents

    def index(self, agent: str) -> list[SkillSummary]:
        """Name, version and one line for each skill the agent's manifest lists."""
        out: list[SkillSummary] = []
        for name in self._agents.get(agent).skills:
            front, _ = self._front(name)
            out.append(
                SkillSummary(name=name, version=front.version, description=front.description)
            )
        return out

    def load(self, name: str) -> Skill:
        front, body = self._front(name)
        scripts = self._root / name / "scripts"
        entry = scripts / "run.py"
        if not entry.is_file():
            raise ManifestInvalid(f"{entry}: entry script is missing")
        return Skill(
            name=name,
            version=front.version,
            description=front.description,
            instructions=body,
            script=entry.read_text(),
            scripts=sorted(str(p.relative_to(scripts)) for p in scripts.rglob("*.py")),
            tools=front.tools,
            inputs=front.inputs,
            outputs=front.outputs,
            script_only=front.code == "script",
        )

    def _front(self, name: str) -> tuple[SkillFront, str]:
        path = self._root / name / "SKILL.md"
        if not path.is_file():
            raise NotFound(f"skill {name}")
        meta, body = split_front_matter(path)
        nested = meta.get("metadata")
        if "version" not in meta and isinstance(nested, dict):
            inner = cast(dict[str, object], nested).get("version")
            if inner is not None:
                meta = {**meta, "version": inner}
        if meta.get("version") is not None:
            meta = {**meta, "version": str(meta["version"])}
        try:
            front = SkillFront.model_validate(meta)
        except ValidationError as exc:
            raise ManifestInvalid(f"{path}: {exc}") from exc
        if front.name != name:
            raise ManifestInvalid(f"{path}: name {front.name!r} must match folder {name!r}")
        unknown = [t for t in front.tools if t not in CATALOG]
        if unknown:
            raise ManifestInvalid(f"{path}: unknown tools {unknown}")
        bad = [i for i in front.inputs if i not in SKILL_INPUTS]
        if bad:
            raise ManifestInvalid(f"{path}: unknown inputs {bad}; use {list(SKILL_INPUTS)}")
        return front, body
