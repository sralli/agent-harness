"""Skills read from `skills/<name>/SKILL.md` and `scripts/run.py`."""

from __future__ import annotations

from pathlib import Path
from typing import cast

import yaml
from pydantic import ValidationError

from harness.domain.errors import ManifestInvalid, NotFound
from harness.domain.results import OutputContract, Skill, SkillSummary


class FilesystemSkills:
    def __init__(self, root: Path) -> None:
        self._root = root

    def _read(self, name: str) -> tuple[dict[str, object], str]:
        path = self._root / name / "SKILL.md"
        if not path.is_file():
            raise NotFound(f"skill {name}")
        parts = path.read_text().split("---", 2)
        if len(parts) != 3:
            raise ManifestInvalid(f"skill {name}: SKILL.md needs front matter between --- lines")
        meta = yaml.safe_load(parts[1])
        if not isinstance(meta, dict):
            raise ManifestInvalid(f"skill {name}: front matter is not a mapping")
        return meta, parts[2].strip()  # pyright: ignore[reportUnknownVariableType]

    def _version(self, name: str, meta: dict[str, object]) -> str:
        nested = meta.get("metadata")
        source: dict[str, object] = (
            cast(dict[str, object], nested) if isinstance(nested, dict) else meta
        )
        raw = source.get("version")
        if raw is None:
            raise ManifestInvalid(f"skill {name}: metadata.version is missing")
        return str(raw)

    def index(self, agent: str) -> list[SkillSummary]:
        out: list[SkillSummary] = []
        for d in sorted(p for p in self._root.iterdir() if (p / "SKILL.md").is_file()):
            meta, _ = self._read(d.name)
            agents = meta.get("agents", [])
            if isinstance(agents, list) and agent in agents:
                out.append(
                    SkillSummary(
                        name=d.name,
                        version=self._version(d.name, meta),
                        description=str(meta.get("description", "")),
                    )
                )
        return out

    def load(self, name: str) -> Skill:
        meta, body = self._read(name)
        tools = meta.get("tools", [])
        scripts_dir = self._root / name / "scripts"
        return Skill(
            name=name,
            version=self._version(name, meta),
            description=str(meta.get("description", "")),
            instructions=body,
            script=(scripts_dir / "run.py").read_text(),
            scripts=sorted(str(p.relative_to(scripts_dir)) for p in scripts_dir.rglob("*.py")),
            tools=[str(t) for t in cast(list[object], tools)] if isinstance(tools, list) else [],
            outputs=self._outputs(name, meta),
            script_only=meta.get("code") == "script",
        )

    def _outputs(self, name: str, meta: dict[str, object]) -> list[OutputContract]:
        raw = meta.get("outputs", [])
        if not isinstance(raw, list):
            raise ManifestInvalid(f"skill {name}: outputs must be a list")
        try:
            return [OutputContract.model_validate(item) for item in cast(list[object], raw)]
        except ValidationError as exc:
            raise ManifestInvalid(f"skill {name}: outputs: {exc}") from exc
