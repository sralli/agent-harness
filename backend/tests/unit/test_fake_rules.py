"""WP22 acceptance tests: fake-model rules read the facts they are given."""

import re
import shutil
from pathlib import Path

import pytest
from tests.support import ALICE, make_ctx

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
from harness.adapters.models.fake_rules import MAX_SUBAGENTS, register_fake_rules
from harness.adapters.recording_model import RecordingModel
from harness.adapters.skills_dir import FilesystemSkills
from harness.adapters.stub_gateway import StubGateway
from harness.adapters.subprocess_sandbox import SubprocessSandbox
from harness.core.models import FakeEngine, RuleRegistry
from harness.core.thin_path import ThinPath
from harness.domain.decisions import (
    ExtractInventionOut,
    NextActionDecision,
    RouteDecision,
    SummarizeOut,
    TypeFindingOut,
    VerifyResultsOut,
    WriteCodeOut,
)
from harness.domain.errors import NotFound
from harness.domain.loop import AskUser, FinishPhase, RunSkill, SpawnChecks
from harness.domain.results import ModelInputs
from harness.domain.types import FindingKind, Purpose, RunStatus, StepStatus

BACKEND = Path(__file__).resolve().parents[2]
FIXTURES = BACKEND / "fixtures"


@pytest.fixture
def registry() -> RuleRegistry:
    registry = RuleRegistry()
    register_fake_rules(registry)
    return registry


@pytest.fixture
def engine(registry: RuleRegistry) -> FakeEngine:
    return FakeEngine(registry)


def _in(**facts: object) -> ModelInputs:
    return ModelInputs(facts=dict(facts), instructions="")


def _company_files(root: Path) -> list[Path]:
    return sorted((root / "competitors").glob("*_product.html"))


def _company_names(root: Path) -> list[str]:
    return sorted(p.stem.split("_")[0] for p in (root / "competitors").glob("*_product.*"))


def _company_pages(root: Path) -> list[dict[str, str]]:
    return [
        {"company": p.stem.split("_")[0], "source_id": p.stem, "text": p.read_text()}
        for p in _company_files(root)
    ]


async def _table(engine: FakeEngine, root: Path) -> str:
    out = await engine.decide(
        Purpose.SUMMARIZE,
        _in(template="competitor_table", pages=_company_pages(root)),
        SummarizeOut,
        make_ctx(),
    )
    return out.text


def _copy_fixtures(tmp_path: Path) -> Path:
    root = tmp_path / "fx"
    shutil.copytree(FIXTURES, root)
    return root


async def test_changing_a_fixture_price_changes_the_competitor_table(
    engine: FakeEngine, tmp_path: Path
) -> None:
    root = _copy_fixtures(tmp_path)
    before = await _table(engine, root)
    page = root / "competitors" / "nimbleroom_product.html"
    old = page.read_text()
    assert "$" in old
    page.write_text(re.sub(r"\$\d+", "$99", old, count=1))
    after = await _table(engine, root)
    assert before != after
    assert "$99" in after and "$99" not in before


async def _spawn(engine: FakeEngine, items: list[str]) -> SpawnChecks:
    out = await engine.decide(
        Purpose.NEXT_ACTION,
        _in(phase="check", skills=["check-pages"], items=items),
        NextActionDecision,
        make_ctx(),
    )
    assert isinstance(out.action, SpawnChecks)
    return out.action


async def test_sixth_fixture_competitor_is_capped_at_four_subagents(
    engine: FakeEngine, tmp_path: Path
) -> None:
    root = _copy_fixtures(tmp_path)
    names = _company_names(root)
    assert len(names) == 5
    five = await _spawn(engine, names)
    assert len(five.briefs) == MAX_SUBAGENTS
    # add a sixth competitor file to the fixtures and read the items from the files again
    (root / "competitors" / "sixthco_product.html").write_text(
        "<html><body><h1>SixthCo</h1><p>Plan: $7 per sensor per month.</p></body></html>"
    )
    names = _company_names(root)
    assert len(names) == 6
    six = await _spawn(engine, names)
    assert len(six.briefs) == MAX_SUBAGENTS  # capped, not five
    holding = [b for b in six.briefs if "sixthco" in b.objective]
    assert len(holding) == 1  # the new company is checked in exactly one brief
    for name in names:
        assert sum(name in b.objective for b in six.briefs) == 1
    # below the cap the count follows the items
    counts = [len((await _spawn(engine, names[:n])).briefs) for n in (2, 3, 4)]
    assert counts == [2, 3, 4]
    assert len({b.subtask_id for b in six.briefs}) == len(six.briefs)


async def test_one_item_does_not_spawn_and_skills_run_in_order(engine: FakeEngine) -> None:
    ctx = make_ctx()
    one = _in(phase="p", skills=["a", "b"], items=["x"])
    out = await engine.decide(Purpose.NEXT_ACTION, one, NextActionDecision, ctx)
    assert out.action == RunSkill(skill="a")
    done = _in(phase="p", skills=["a", "b"], done_skills=["a"])
    out = await engine.decide(Purpose.NEXT_ACTION, done, NextActionDecision, ctx)
    assert out.action == RunSkill(skill="b")
    end = _in(phase="p", skills=["a"], done_skills=["a"])
    out = await engine.decide(Purpose.NEXT_ACTION, end, NextActionDecision, ctx)
    assert out.action == FinishPhase(phase="p")
    ask = _in(phase="p", pending_question={"question": "Which?", "options": ["A", "B"]})
    out = await engine.decide(Purpose.NEXT_ACTION, ask, NextActionDecision, ctx)
    assert out.action == AskUser(question="Which?", options=["A", "B"])


async def test_missing_phase_fact_raises_instead_of_inventing_a_phase(engine: FakeEngine) -> None:
    with pytest.raises(NotFound):
        await engine.decide(Purpose.NEXT_ACTION, _in(skills=["a"]), NextActionDecision, make_ctx())


async def test_thin_path_runs_offline_on_the_fake_rules(
    registry: RuleRegistry, tmp_path: Path
) -> None:
    """The existing end-to-end path completes with these rules as its model."""
    # The rules run the first offered skill, so offer only the demo skill.
    skills_root = tmp_path / "skills"
    shutil.copytree(BACKEND / "skills" / "demo-echo", skills_root / "demo-echo")
    clock = SystemClock()
    events, steps, runs = MemoryEventSink(), MemoryStepStore(), MemoryRunStore()
    artifacts = MemoryArtifactStore()
    path = ThinPath(
        model=RecordingModel(FakeEngine(registry), MemoryModelCallStore(), clock, mode="fake"),
        sandbox=SubprocessSandbox(StubGateway(artifacts, MemoryToolCallLog(), clock, events)),
        skills=FilesystemSkills(skills_root),
        steps=steps,
        runs=runs,
        code_runs=MemoryCodeRunStore(),
        checkpoints=MemoryCheckpointStore(),
        events=events,
        clock=clock,
    )
    records = await path.run(ALICE, "t1", "run1", "Who sells camera-free occupancy sensors?")
    assert records and all(r.status is StepStatus.DONE for r in records)
    run = await runs.get(ALICE, "run1")
    assert run is not None and run.status is RunStatus.DONE
    assert len(await artifacts.list_for_user(ALICE)) == 1


async def test_every_rule_answers_from_the_fixture_world_offline(engine: FakeEngine) -> None:
    ctx = make_ctx()
    route = await engine.decide(
        Purpose.ROUTE, _in(message="Which inventions need a patent attorney?"), RouteDecision, ctx
    )
    assert route.agent == "patent"
    route = await engine.decide(
        Purpose.ROUTE, _in(message="Who are our competitors?"), RouteDecision, ctx
    )
    assert route.agent == "research"

    notes = [
        {"id": p.name, "text": p.read_text()} for p in sorted((FIXTURES / "notes").glob("*.md"))
    ]
    inv = await engine.decide(Purpose.EXTRACT_INVENTION, _in(notes=notes), ExtractInventionOut, ctx)
    assert [i.name.split()[0] for i in inv.inventions] == ["INV-1", "INV-2", "INV-3", "INV-4"]
    by_id = {i.name.split()[0]: i for i in inv.inventions}
    assert by_id["INV-1"].missing_details == []
    assert any("step rule" in d for d in by_id["INV-4"].missing_details)

    assert (await _table(engine, FIXTURES)).count("\n") >= 5

    code = await engine.decide(
        Purpose.WRITE_CODE,
        _in(template="fetch_and_save", urls=["https://x.example/p"], kind="page-fetch"),
        WriteCodeOut,
        ctx,
    )
    compile(code.code, "<template>", "exec")
    assert code.sdk_modules == ["artifacts", "pages"]


async def test_write_code_needs_its_facts_and_a_known_template(engine: FakeEngine) -> None:
    async def write(**facts: object) -> WriteCodeOut:
        return await engine.decide(Purpose.WRITE_CODE, _in(**facts), WriteCodeOut, make_ctx())

    ok = await write(template="save_artifact", kind="note", content="hi")
    compile(ok.code, "<t>", "exec")
    for bad in (
        {"template": "save_artifact", "kind": "note"},  # no content
        {"template": "save_artifact", "content": "x"},  # no kind
        {"template": "fetch_and_save", "urls": ["u"]},  # no kind
        {"template": "fetch_and_save", "kind": "k"},  # no urls
        {"template": "nope"},
    ):
        with pytest.raises(NotFound):
            await write(**bad)


async def test_type_finding_never_promotes_snippets_or_empty_excerpts(
    engine: FakeEngine,
) -> None:
    async def kind(**facts: object) -> FindingKind:
        out = await engine.decide(Purpose.TYPE_FINDING, _in(**facts), TypeFindingOut, make_ctx())
        return out.kind

    assert await kind(source_kind="snippet", excerpt="Camera-free radar") is FindingKind.UNKNOWN
    assert await kind(source_kind="pricing_page", excerpt="") is FindingKind.UNKNOWN
    assert await kind(source_kind="pricing_page", excerpt="$6") is FindingKind.FACT
    assert await kind(source_kind="vendor_page", excerpt="best") is FindingKind.VENDOR_CLAIM
    assert await kind(source_kind="review", excerpt="loud") is FindingKind.INFERENCE


async def test_verify_results_passes_only_on_explicit_success(engine: FakeEngine) -> None:
    async def gate(**facts: object) -> VerifyResultsOut:
        return await engine.decide(
            Purpose.VERIFY_RESULTS, _in(**facts), VerifyResultsOut, make_ctx()
        )

    ok = await gate(expected=["a"], results=[{"name": "a", "status": "ok"}])
    assert ok.gate.status.value == "passed" and ok.problems == []
    weak = await gate(expected=["a", "b"], results=[{"name": "a", "status": "unverified"}])
    assert weak.gate.status.value == "partial" and len(weak.problems) == 2
    assert (await gate(expected=["a"], results=[])).gate.status.value == "blocked"
    # nothing to check is not a pass
    assert (await gate(results=[{"name": "a", "status": "ok"}])).gate.status.value == "blocked"
    assert (await gate(expected=[], results=[])).gate.status.value == "blocked"
    # a missing status is a gap, not a pass
    nostatus = await gate(
        expected=["a", "b"], results=[{"name": "a"}, {"name": "b", "status": "ok"}]
    )
    assert nostatus.gate.status.value == "partial" and nostatus.problems == ["a: no status given"]
    # any status that is not explicit success is a gap
    for status in ("unknown", "blocked", "error"):
        res = await gate(
            expected=["a", "b"],
            results=[{"name": "a", "status": status}, {"name": "b", "status": "ok"}],
        )
        assert res.gate.status.value == "partial", status


def test_every_purpose_has_a_rule(registry: RuleRegistry) -> None:
    for purpose in Purpose:
        registry.get(purpose)
