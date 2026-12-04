"""Create a working agent folder (and one starter skill) from a template.

Usage: python scripts/new_agent.py <name>

Writes backend/agents/<name>/{agent.yaml,SKILL.md,phases.py} and backend/skills/<name>-starter/.
The starter skill calls no tools, so the new agent loads and runs with no other change.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAME = re.compile(r"^[a-z][a-z0-9-]{1,30}$")

AGENT_YAML = """name: {name}
description: TODO one sentence on what this agent is for.
can:
  - TODO a short thing this agent does
  - TODO another short thing it does
examples:
  - TODO an example request a person could type
  - TODO another example request
phases:
  - name: work
    gate: work_gate
    skills: [{name}-starter]
tools: []
skills: [{name}-starter]
limits:
  cpu_seconds: 5
  memory_mb: 256
  wall_seconds: 10
  max_sdk_calls: 20
"""

AGENT_INSTRUCTIONS = """You are the {name} agent. TODO: say how it should work, in plain steps.
"""

PHASES_PY = '''"""Gates for the {name} agent. Pure functions; import harness_sdk only."""

from harness_sdk.gates import GateInput, GateResult, GateStatus


def work_gate(gate_input: GateInput) -> GateResult:
    """Passes when a step of this phase finished. TODO: tighten it for the real work."""
    if any(step.status == "done" for step in gate_input.steps):
        return GateResult(status=GateStatus.PASSED)
    return GateResult(status=GateStatus.BLOCKED, reason="no step of this phase has finished")
'''

SKILL_MD = """---
name: {name}-starter
description: Starter skill for {name}. Replace with a real one.
version: "1"
tools: []
---

Replace this skill. It returns a fixed message and calls no tools.
"""

SKILL_RUN = '''"""{name}-starter: returns one fixed message."""

from harness_sdk import finish

finish("{name} starter ran")
'''


def scaffold(name: str, agents_root: Path, skills_root: Path) -> Path:
    """Create the agent folder and its starter skill. Raises ValueError or FileExistsError."""
    if not NAME.match(name):
        raise ValueError(
            "name must be lowercase letters, digits and dashes, starting with a letter"
        )
    agent_dir = agents_root / name
    skill_dir = skills_root / f"{name}-starter"
    if agent_dir.exists() or skill_dir.exists():
        raise FileExistsError(f"{name} already exists")
    (skill_dir / "scripts").mkdir(parents=True)
    agent_dir.mkdir(parents=True)
    (agent_dir / "agent.yaml").write_text(AGENT_YAML.format(name=name))
    (agent_dir / "SKILL.md").write_text(AGENT_INSTRUCTIONS.format(name=name))
    (agent_dir / "phases.py").write_text(PHASES_PY.format(name=name))
    (skill_dir / "SKILL.md").write_text(SKILL_MD.format(name=name))
    (skill_dir / "scripts" / "run.py").write_text(SKILL_RUN.format(name=name))
    return agent_dir


def main(argv: list[str], root: Path = ROOT) -> int:
    """`argv` is sys.argv; `root` is the repo root (tests pass a temporary one)."""
    if len(argv) != 2:
        print("usage: python scripts/new_agent.py <name>", file=sys.stderr)
        return 2
    try:
        folder = scaffold(
            argv[1], root / "backend" / "agents", root / "backend" / "skills"
        )
    except (ValueError, FileExistsError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"created {folder.relative_to(root)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
