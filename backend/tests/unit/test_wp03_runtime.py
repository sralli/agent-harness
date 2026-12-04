"""WP03 acceptance tests: agents and skills runtime."""

import importlib.util
import sys
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest
from harness_sdk.gates import GateInput, GateResult, GateStatus, StepView
from tests.support import ALICE, make_ctx

from harness.adapters.fake_model import FakeModel
from harness.adapters.memory import (
    MemoryArtifactStore,
    MemoryCheckpointStore,
    MemoryCodeRunStore,
    MemoryEventSink,
    MemoryModelCallStore,
    MemoryRunStore,
    MemoryStepStore,
    MemoryToolCallLog,
    SystemClock,
)
from harness.adapters.plugins import PluginSkills, YamlAgentRegistry
from harness.adapters.recording_model import RecordingModel
from harness.adapters.stub_gateway import StubGateway
from harness.adapters.subprocess_sandbox import SubprocessSandbox
from harness.core.skills import SkillResolver, effective_tools, render_skill_index
from harness.core.thin_path import ThinPath
from harness.domain.errors import ManifestInvalid, NotFound, PermissionDenied
from harness.domain.types import CodeRunStatus, StepStatus, ToolOutcome

LIMITS = "limits: {cpu_seconds: 5, memory_mb: 256, wall_seconds: 10, max_sdk_calls: 5}\n"
REPO = Path(__file__).resolve().parents[3]


def _scaffold() -> ModuleType:
    spec = importlib.util.spec_from_file_location("new_agent", REPO / "scripts" / "new_agent.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["new_agent"] = mod
    spec.loader.exec_module(mod)
    return mod


def _write_skill(root: Path, name: str, tools: str, version: str = "2") -> None:
    d = root / name
    (d / "scripts").mkdir(parents=True)
    (d / "SKILL.md").write_text(
        f'---\nname: {name}\ndescription: Does {name}.\nversion: "{version}"\n'
        f"tools: {tools}\n---\nBody of {name}.\n"
    )
    (d / "scripts" / "run.py").write_text(
        "from harness_sdk import artifacts, finish\n"
        "r = artifacts.save('k', 'c')\nfinish(r['artifact_id'])\n"
    )


def _write_agent(root: Path, name: str, tools: str, skills: str) -> None:
    d = root / name
    d.mkdir(parents=True)
    (d / "agent.yaml").write_text(
        f"name: {name}\ndescription: Agent {name}.\ntools: {tools}\nskills: {skills}\n"
        "phases:\n  - {name: work, gate: work_gate}\n"
        "limits: {cpu_seconds: 5, memory_mb: 256, wall_seconds: 10, max_sdk_calls: 5}\n"
    )
    (d / "SKILL.md").write_text(f"Instructions for {name}.\n")
    (d / "phases.py").write_text("")


def _sandbox() -> SubprocessSandbox:
    gw = StubGateway(MemoryArtifactStore(), MemoryToolCallLog(), SystemClock(), MemoryEventSink())
    return SubprocessSandbox(gw)


# --- acceptance 1 -------------------------------------------------------------------------
def _load_gate(agent_dir: Path, name: str) -> Callable[[GateInput], GateResult]:
    spec = importlib.util.spec_from_file_location(f"{name}_phases", agent_dir / "phases.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return getattr(mod, name)


async def test_scaffolded_third_agent_loads_and_runs_without_harness_changes(
    tmp_path: Path,
) -> None:
    code = _scaffold().main(["new_agent.py", "third"], root=tmp_path)  # the script entry point
    assert code == 0
    agents, skills = tmp_path / "backend" / "agents", tmp_path / "backend" / "skills"
    registry = YamlAgentRegistry(agents, skills)
    assert "third" in registry.names()
    manifest = registry.get("third")
    assert manifest.skills and manifest.instructions
    resolver = SkillResolver(registry, PluginSkills(skills, registry))
    resolved = resolver.resolve("third", manifest.skills[0])
    out = await _sandbox().run(
        make_ctx(agent="third", allowed_tools=resolved.allowed_tools),
        resolved.skill.script,
        ["harness_sdk"],
        manifest.limits,
        resolved.allowed_tools,
        skills / manifest.skills[0] / "scripts",
    )
    assert out.status is CodeRunStatus.OK, out.error
    gate = _load_gate(agents / "third", manifest.phases[0].gate)
    done = GateInput(phase="work", steps=[StepView(phase="work", status="done")], artifacts=[])
    assert gate(done).status is GateStatus.PASSED
    empty = GateInput(phase="work", steps=[], artifacts=[])
    blocked = gate(empty)
    assert blocked.status is GateStatus.BLOCKED and blocked.reason


def test_scaffold_refuses_bad_or_existing_names(tmp_path: Path) -> None:
    mod = _scaffold()
    assert mod.main(["new_agent.py", "fourth"], root=tmp_path) == 0
    assert mod.main(["new_agent.py", "fourth"], root=tmp_path) == 1
    assert mod.main(["new_agent.py", "Bad Name"], root=tmp_path) == 1
    assert mod.main(["new_agent.py"], root=tmp_path) == 2


def test_a_manifest_may_list_any_catalog_tool_and_an_unknown_tool_is_rejected(
    tmp_path: Path,
) -> None:
    agents, skills = tmp_path / "agents", tmp_path / "skills"
    _write_skill(skills, "saver", "[artifacts.save]")
    _write_agent(agents, "third", "[artifacts.save]", "[saver]")  # the manifest is the grant
    assert YamlAgentRegistry(agents, skills).get("third").tools == ["artifacts.save"]
    _write_agent(agents, "fourth", "[no.such_tool]", "[saver]")
    with pytest.raises(ManifestInvalid, match="unknown tools"):
        YamlAgentRegistry(agents, skills)


@pytest.mark.parametrize(
    "limits",
    [
        "",
        "limits: {}\n",
        "limits: {cpu_seconds: 5}\n",
    ],
)
def test_missing_limits_fail_loudly(limits: str, tmp_path: Path) -> None:
    d = tmp_path / "agents" / "a"
    d.mkdir(parents=True)
    (d / "agent.yaml").write_text(
        "name: a\ndescription: d\ntools: []\nskills: []\nphases: []\n" + limits
    )
    (d / "SKILL.md").write_text("x")
    with pytest.raises(ManifestInvalid):
        YamlAgentRegistry(tmp_path / "agents", tmp_path / "skills")


# --- acceptance 2 -------------------------------------------------------------------------
async def test_skill_asking_for_a_tool_its_agent_lacks_cannot_call_it(tmp_path: Path) -> None:
    agents, skills = tmp_path / "agents", tmp_path / "skills"
    _write_skill(skills, "saver", "[artifacts.save]")
    # A catalog agent that may use artifacts.save in general, but whose manifest omits it.
    _write_agent(agents, "research", "[docs.list]", "[saver]")
    registry = YamlAgentRegistry(agents, skills)
    resolved = SkillResolver(registry, PluginSkills(skills, registry)).resolve("research", "saver")
    assert resolved.allowed_tools == ()
    assert resolved.refused_tools == ("artifacts.save",)
    out = await _sandbox().run(
        make_ctx(agent="research", allowed_tools=resolved.allowed_tools),
        resolved.skill.script,
        ["harness_sdk"],
        registry.get("research").limits,
        resolved.allowed_tools,
    )
    assert out.calls and out.calls[0].result.outcome is ToolOutcome.DENIED
    # Control: the same skill with the tool in the manifest is allowed through.
    _write_agent(tmp_path / "other", "research", "[docs.list, artifacts.save]", "[saver]")
    (agents / "research" / "agent.yaml").write_text(
        (tmp_path / "other" / "research" / "agent.yaml").read_text()
    )
    registry.reload()
    again = SkillResolver(registry, PluginSkills(skills, registry)).resolve("research", "saver")
    ok = await _sandbox().run(
        make_ctx(agent="research", allowed_tools=again.allowed_tools),
        again.skill.script,
        ["harness_sdk"],
        registry.get("research").limits,
        again.allowed_tools,
    )
    assert ok.status is CodeRunStatus.OK


def test_effective_tools_is_the_intersection() -> None:
    assert effective_tools(["a", "b", "c"], ["c", "x", "a"]) == ("c", "a")
    assert effective_tools(["a"], []) == ()


# --- acceptance 3 -------------------------------------------------------------------------
async def test_every_step_that_ran_a_skill_stores_name_at_version(tmp_path: Path) -> None:
    agents, skills = tmp_path / "agents", tmp_path / "skills"
    _write_skill(skills, "saver", "[artifacts.save]", version="7")
    _write_agent(agents, "research", "[artifacts.save]", "[saver]")
    registry = YamlAgentRegistry(agents, skills)
    clock, events = SystemClock(), MemoryEventSink()
    steps = MemoryStepStore()
    path = ThinPath(
        model=RecordingModel(FakeModel(), MemoryModelCallStore(), clock, mode="fake"),
        sandbox=SubprocessSandbox(
            StubGateway(MemoryArtifactStore(), MemoryToolCallLog(), clock, events)
        ),
        skills=PluginSkills(skills, registry),  # this package's loader, injected
        steps=steps,
        runs=MemoryRunStore(),
        code_runs=MemoryCodeRunStore(),
        checkpoints=MemoryCheckpointStore(),
        events=events,
        clock=clock,
    )
    records = await path.run(ALICE, "t1", "run1", "who sells occupancy sensors?")
    ran = [s for s in records if s.phase == "run_skill"]
    assert len(ran) == 1 and ran[0].status is StepStatus.DONE
    assert ran[0].skill == "saver@7"  # version comes from the SKILL.md front matter
    assert all(s.skill is None for s in records if s.phase != "run_skill")


def test_resolved_skill_carries_name_at_version(tmp_path: Path) -> None:
    agents, skills = tmp_path / "agents", tmp_path / "skills"
    _write_skill(skills, "saver", "[artifacts.save]", version="7")
    _write_agent(agents, "research", "[artifacts.save]", "[saver]")
    registry = YamlAgentRegistry(agents, skills)
    resolved = SkillResolver(registry, PluginSkills(skills, registry)).resolve("research", "saver")
    assert resolved.ref == "saver@7" and resolved.allowed_tools == ("artifacts.save",)


# --- loading rules ------------------------------------------------------------------------
def test_index_lists_only_the_agents_skills_one_line_each(tmp_path: Path) -> None:
    agents, skills = tmp_path / "agents", tmp_path / "skills"
    _write_skill(skills, "one", "[]")
    _write_skill(skills, "two", "[]")
    _write_agent(agents, "a", "[]", "[one]")
    registry = YamlAgentRegistry(agents, skills)
    index = PluginSkills(skills, registry).index("a")
    assert [s.name for s in index] == ["one"]
    assert render_skill_index(index) == "- one@2: Does one."


def test_unknown_skill_for_agent_is_denied_and_unknown_agent_not_found(tmp_path: Path) -> None:
    agents, skills = tmp_path / "agents", tmp_path / "skills"
    _write_skill(skills, "one", "[]")
    _write_skill(skills, "two", "[]")
    _write_agent(agents, "a", "[]", "[one]")
    registry = YamlAgentRegistry(agents, skills)
    resolver = SkillResolver(registry, PluginSkills(skills, registry))
    with pytest.raises(PermissionDenied):
        resolver.resolve("a", "two")
    with pytest.raises(NotFound):
        registry.get("nope")


@pytest.mark.parametrize(
    "yaml_text",
    [
        "name: a\n",  # missing fields
        "name: a\ndescription: d\ntools: [no.such.tool]\nskills: []\nphases: []\n" + LIMITS,
        "name: a\ndescription: d\ntools: []\nskills: [ghost]\nphases: []\n" + LIMITS,
        "name: other\ndescription: d\ntools: []\nskills: []\nphases: []\n" + LIMITS,
        "name: a\ndescription: d\ntools: []\nskills: []\nphases: []\n" + LIMITS + "surprise: 1\n",
        ": : not yaml [",
    ],
)
def test_bad_agent_manifest_fails_loudly(tmp_path: Path, yaml_text: str) -> None:
    (tmp_path / "agents" / "a").mkdir(parents=True)
    (tmp_path / "agents" / "a" / "agent.yaml").write_text(yaml_text)
    (tmp_path / "agents" / "a" / "SKILL.md").write_text("x")
    with pytest.raises(ManifestInvalid):
        YamlAgentRegistry(tmp_path / "agents", tmp_path / "skills")


@pytest.mark.parametrize(
    "front",
    [
        "name: s\ndescription: d\ntools: []",  # no version
        "name: s\ndescription: d\nmetadata: {author: x}\ntools: []",  # metadata, no version
        "name: s\ndescription: d\nversion:\ntools: []",  # empty version
        "name: wrong\ndescription: d\nversion: '1'\ntools: []",  # name != folder
        "name: s\nversion: '1'\ntools: []",  # no description
        "name: s\ndescription: d\nversion: '1'\ntools: [no.such.tool]",
    ],
)
def test_bad_skill_fails_loudly(tmp_path: Path, front: str) -> None:
    d = tmp_path / "skills" / "s"
    (d / "scripts").mkdir(parents=True)
    (d / "SKILL.md").write_text(f"---\n{front}\n---\nbody\n")
    (d / "scripts" / "run.py").write_text("pass\n")
    registry = YamlAgentRegistry(tmp_path / "agents", tmp_path / "skills")
    with pytest.raises(ManifestInvalid):
        PluginSkills(tmp_path / "skills", registry).load("s")


def test_failed_reload_keeps_the_old_set(tmp_path: Path) -> None:
    agents, skills = tmp_path / "agents", tmp_path / "skills"
    _write_agent(agents, "a", "[]", "[]")
    registry = YamlAgentRegistry(agents, skills)
    (agents / "a" / "agent.yaml").write_text("name: a\n")
    with pytest.raises(ManifestInvalid):
        registry.reload()
    assert registry.get("a").name == "a"


def test_real_repo_skills_and_agents_load() -> None:
    registry = YamlAgentRegistry(REPO / "backend" / "agents", REPO / "backend" / "skills")
    PluginSkills(REPO / "backend" / "skills", registry).load("demo-echo")
