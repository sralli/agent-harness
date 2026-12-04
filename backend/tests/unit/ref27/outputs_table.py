"""The table of each skill's declared outputs, as docs/architecture.md prints it."""

from __future__ import annotations

from tests.unit.ref27.support import SKILLS

from harness.api.wiring import BACKEND


def outputs_table() -> str:
    head = "| Skill | Artifact kind | Required fields | Grounding and rules |"
    rows = [head, "|---|---|---|---|"]
    for path in sorted((BACKEND / "skills").iterdir()):
        for c in SKILLS.load(path.name).outputs if (path / "SKILL.md").is_file() else []:
            grounded = [g.at.replace("|", "\\|") for g in c.grounded]
            rules = list(dict.fromkeys(r.name for r in c.rules))
            kind = f"`{c.kind}`" + ("" if c.required else " (when saved)")
            fields = ", ".join(c.fields) or ("a list" if c.shape == "list" else "none")
            rest = "; ".join(
                part
                for part in (
                    "grounded: " + ", ".join(f"`{g}`" for g in grounded) if grounded else "",
                    "rules: " + ", ".join(rules) if rules else "",
                )
                if part
            )
            rows.append(f"| {path.name} | {kind} | {fields} | {rest or 'shape only'} |")
    return "\n".join(rows)
