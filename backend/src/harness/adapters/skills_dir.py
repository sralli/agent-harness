"""Skills read from `skills/<name>/SKILL.md` and `scripts/run.py`."""

from __future__ import annotations

from pathlib import Path
from typing import cast

import yaml

from harness.domain.errors import NotFound
from harness.domain.results import Skill, SkillSummary


class FilesystemSkills:
    def __init__(self, root: Path) -> None:
        self._root = root

    def _read(self, name: str) -> tuple[dict[str, object], str]:
        path = self._root / name / "SKILL.md"
        if not path.is_file():
            raise NotFound(f"skill {name}")
        _, front, body = path.read_text().split("---", 2)
        meta = yaml.safe_load(front)
        return (meta if isinstance(meta, dict) else {}), body.strip()  # pyright: ignore[reportUnknownVariableType]

    def index(self, agent: str) -> list[SkillSummary]:
        out: list[SkillSummary] = []
        for d in sorted(p for p in self._root.iterdir() if (p / "SKILL.md").is_file()):
            meta, _ = self._read(d.name)
            agents = meta.get("agents", [])
            if isinstance(agents, list) and agent in agents:
                out.append(SkillSummary(name=d.name, description=str(meta.get("description", ""))))
        return out

    def load(self, name: str) -> Skill:
        meta, body = self._read(name)
        tools = meta.get("tools", [])
        return Skill(
            name=name,
            description=str(meta.get("description", "")),
            instructions=body,
            script=(self._root / name / "scripts" / "run.py").read_text(),
            tools=[str(t) for t in cast(list[object], tools)] if isinstance(tools, list) else [],
        )
