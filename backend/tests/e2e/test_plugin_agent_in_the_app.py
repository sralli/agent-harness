"""R52: a third agent dropped into the agents folder runs through the app with no harness edits.

The agent folder is the only thing added: its manifest says which tools it holds and which skills
each phase runs. The app (`build_chat`: router, parent loop, skills, tool door) does the rest, and
the tool door denies a tool the manifest does not list, whatever the skill asks for.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from tests.support import ALICE

from harness.api.agui.seams import TextReply, TextStream
from harness.api.wiring import BACKEND, build_chat
from harness.domain.types import RunStatus, StepStatus, ToolOutcome

AGENT_YAML = """name: scout
description: Lists the documents on file and saves a one-line report. A plug-in agent.
phases:
  - name: look
    gate: look_gate
    skills: [scout-look]
tools: [docs.list, artifacts.save]
skills: [scout-look]
limits: {cpu_seconds: 5, memory_mb: 256, wall_seconds: 10, max_sdk_calls: 10}
"""

PHASES = '''"""Gates for scout."""

from harness_sdk.gates import GateInput, GateResult, GateStatus


def look_gate(gate_input: GateInput) -> GateResult:
    if any(s.status == "done" for s in gate_input.steps):
        return GateResult(status=GateStatus.PASSED)
    return GateResult(status=GateStatus.BLOCKED, reason="no step finished")
'''

SKILL_MD = """---
name: scout-look
metadata:
  version: "1"
description: List documents, try a patent search, save what happened.
tools: [docs.list, patents.search, artifacts.save]
---

The skill asks for a tool the agent does not hold; the tool door says no.
"""

SKILL_RUN = '''"""scout-look: one allowed call, one call the manifest does not grant."""

import json

from harness_sdk import artifacts, docs, finish, patents
from harness_sdk.client import ToolError

listed = docs.list(query="")["items"]
try:
    patents.search(query="occupancy")
    patent_search = "allowed"
except ToolError as err:
    patent_search = str(err)
ref = artifacts.save(
    kind="scout-report",
    content=json.dumps({"documents": len(listed), "patent_search": patent_search}),
)
finish(json.dumps({"artifact": ref["artifact_id"] + "@" + str(ref["version"])}))
'''


def drop_in_scout(root: Path) -> tuple[Path, Path]:
    agents, skills = root / "agents", root / "skills"
    shutil.copytree(BACKEND / "agents", agents, ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(BACKEND / "skills", skills, ignore=shutil.ignore_patterns("__pycache__"))
    (agents / "scout").mkdir()
    (agents / "scout" / "agent.yaml").write_text(AGENT_YAML)
    (agents / "scout" / "SKILL.md").write_text("You are the scout agent.\n")
    (agents / "scout" / "phases.py").write_text(PHASES)
    (skills / "scout-look" / "scripts").mkdir(parents=True)
    (skills / "scout-look" / "SKILL.md").write_text(SKILL_MD)
    (skills / "scout-look" / "scripts" / "run.py").write_text(SKILL_RUN)
    return agents, skills


async def test_a_dropped_in_agent_runs_with_its_own_tools_and_is_denied_the_rest(
    tmp_path: Path,
) -> None:
    agents, skills = drop_in_scout(tmp_path)
    stack = build_chat("fake", {}, agents_dir=agents, skills_dir=skills)
    signals = [
        s async for s in stack.graph.start(ALICE, "t-scout", "run-scout", "Ask the scout to look.")
    ]
    assert any(isinstance(s, TextReply) and "Scout finished" in s.text for s in signals)
    steps = await stack.steps.list_for_run(ALICE, "run-scout")
    assert {s.agent for s in steps} == {"scout"}
    assert any(s.skill == "scout-look@1" and s.status is StepStatus.DONE for s in steps)
    calls = {c.tool: c.outcome for c in await stack.tool_calls.list_for_run(ALICE, "run-scout")}
    assert calls["docs.list"] is ToolOutcome.OK  # listed in the manifest
    assert calls["artifacts.save"] is ToolOutcome.OK
    assert calls["patents.search"] is ToolOutcome.DENIED  # the catalog has it, the manifest not
    saved = [a for a in await stack.artifacts.list_for_user(ALICE) if a.kind == "scout-report"]
    assert "may not use patents.search" in json.loads(saved[0].content)["patent_search"]


async def test_the_built_in_agents_do_not_gain_the_new_agents_tools(tmp_path: Path) -> None:
    agents, skills = drop_in_scout(tmp_path)
    stack = build_chat("fake", {}, agents_dir=agents, skills_dir=skills)
    # Research still runs on the same stack: its own manifest and phases are untouched.
    signals = [
        s
        async for s in stack.graph.start(
            ALICE, "t-research", "run-research", "Research who already solves occupancy sensing."
        )
    ]
    answer = [s for s in signals if isinstance(s, TextStream)]
    assert len(answer) == 1  # the run finished with its report, written out as the answer
    assert answer[0].text.startswith("The research run recorded ")  # the report, not a failure line
    assert not any(isinstance(s, TextReply) and "stopped" in s.text for s in signals)
    run = await stack.runs.get(ALICE, "run-research")
    assert run is not None and run.status is RunStatus.DONE
