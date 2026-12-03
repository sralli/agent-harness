"""WP22 acceptance tests: fake-model rules read the facts they are given."""

import shutil
from pathlib import Path

from tests.support import make_ctx

from harness.adapters.models.fake_rules import MAX_SUBAGENTS, register_fake_rules
from harness.core.models import FakeEngine, RuleRegistry
from harness.domain.decisions import (
    OUTPUT_SCHEMAS,
    ExtractInventionOut,
    NextActionDecision,
    RouteDecision,
    SummarizeOut,
    TypeFindingOut,
    VerifyResultsOut,
    WriteCodeOut,
)
from harness.domain.loop import AskUser, FinishPhase, RunSkill, SpawnChecks
from harness.domain.results import ModelInputs
from harness.domain.types import FindingKind, Purpose

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"
REGISTRY = RuleRegistry()
register_fake_rules(REGISTRY)
ENGINE = FakeEngine(REGISTRY)


def _in(**facts: object) -> ModelInputs:
    return ModelInputs(facts=dict(facts), instructions="")


def _company_pages(root: Path) -> list[dict[str, str]]:
    pages = sorted((root / "competitors").glob("*_product.html"))
    return [
        {"company": p.stem.split("_")[0], "source_id": p.stem, "text": p.read_text()} for p in pages
    ]


async def _table(root: Path) -> str:
    out = await ENGINE.decide(
        Purpose.SUMMARIZE,
        _in(template="competitor_table", pages=_company_pages(root)),
        SummarizeOut,
        make_ctx(),
    )
    return out.text


async def test_changing_a_fixture_price_changes_the_competitor_table(tmp_path: Path) -> None:
    root = tmp_path / "fx"
    shutil.copytree(FIXTURES, root)
    before = await _table(root)
    page = root / "competitors" / "nimbleroom_product.html"
    old = page.read_text()
    assert "$" in old
    import re

    page.write_text(re.sub(r"\$\d+", "$99", old, count=1))
    after = await _table(root)
    assert before != after
    assert "$99" in after and "$99" not in before


def _items(n: int) -> list[str]:
    return [f"company-{i}" for i in range(n)]


async def _spawn(items: list[str]) -> SpawnChecks:
    out = await ENGINE.decide(
        Purpose.NEXT_ACTION,
        _in(phase="check", skills=["check-pages"], items=items),
        NextActionDecision,
        make_ctx(),
    )
    assert isinstance(out.action, SpawnChecks)
    return out.action


async def test_sixth_fixture_competitor_is_capped_at_four_subagents() -> None:
    fixture_count = len(list((FIXTURES / "competitors").glob("*_product.*")))
    assert fixture_count == 5
    counts = [len((await _spawn(_items(n))).briefs) for n in (2, 3, 4, fixture_count, 6)]
    assert counts == [2, 3, 4, MAX_SUBAGENTS, MAX_SUBAGENTS]
    sixth = await _spawn(_items(6))
    covered = [name for b in sixth.briefs for name in _items(6) if name in b.objective]
    assert sorted(covered) == _items(6)  # the sixth is checked inside a brief, not dropped
    assert len({b.subtask_id for b in sixth.briefs}) == len(sixth.briefs)


async def test_one_item_does_not_spawn_and_skills_run_in_order() -> None:
    ctx = make_ctx()
    one = _in(phase="p", skills=["a", "b"], items=["x"])
    out = await ENGINE.decide(Purpose.NEXT_ACTION, one, NextActionDecision, ctx)
    assert out.action == RunSkill(skill="a")
    done = _in(phase="p", skills=["a", "b"], done_skills=["a"])
    out = await ENGINE.decide(Purpose.NEXT_ACTION, done, NextActionDecision, ctx)
    assert out.action == RunSkill(skill="b")
    end = _in(phase="p", skills=["a"], done_skills=["a"])
    out = await ENGINE.decide(Purpose.NEXT_ACTION, end, NextActionDecision, ctx)
    assert out.action == FinishPhase(phase="p")
    ask = _in(phase="p", pending_question={"question": "Which?", "options": ["A", "B"]})
    out = await ENGINE.decide(Purpose.NEXT_ACTION, ask, NextActionDecision, ctx)
    assert out.action == AskUser(question="Which?", options=["A", "B"])


async def test_full_demo_runs_offline_on_the_fake_model() -> None:
    """Every purpose answers from the fixture world with no network and no key."""
    ctx = make_ctx()
    route = await ENGINE.decide(
        Purpose.ROUTE, _in(message="Which inventions need a patent attorney?"), RouteDecision, ctx
    )
    assert route.agent == "patent"
    route = await ENGINE.decide(
        Purpose.ROUTE, _in(message="Who are our competitors?"), RouteDecision, ctx
    )
    assert route.agent == "research"

    notes = [
        {"id": p.name, "text": p.read_text()} for p in sorted((FIXTURES / "notes").glob("*.md"))
    ]
    inv = await ENGINE.decide(Purpose.EXTRACT_INVENTION, _in(notes=notes), ExtractInventionOut, ctx)
    assert [i.name.split()[0] for i in inv.inventions] == ["INV-1", "INV-2", "INV-3", "INV-4"]
    by_id = {i.name.split()[0]: i for i in inv.inventions}
    assert by_id["INV-1"].missing_details == []
    assert any("step rule" in d for d in by_id["INV-4"].missing_details)

    table = await _table(FIXTURES)
    assert table.count("\n") >= 5

    code = await ENGINE.decide(
        Purpose.WRITE_CODE,
        _in(template="fetch_and_save", urls=["https://x.example/p"], kind="page-fetch"),
        WriteCodeOut,
        ctx,
    )
    compile(code.code, "<template>", "exec")
    assert code.sdk_modules == ["artifacts", "pages"]


async def test_type_finding_never_promotes_snippets_or_empty_excerpts() -> None:
    async def kind(**facts: object) -> FindingKind:
        out = await ENGINE.decide(Purpose.TYPE_FINDING, _in(**facts), TypeFindingOut, make_ctx())
        return out.kind

    assert await kind(source_kind="snippet", excerpt="Camera-free radar") is FindingKind.UNKNOWN
    assert await kind(source_kind="pricing_page", excerpt="") is FindingKind.UNKNOWN
    assert await kind(source_kind="pricing_page", excerpt="$6") is FindingKind.FACT
    assert await kind(source_kind="vendor_page", excerpt="best") is FindingKind.VENDOR_CLAIM
    assert await kind(source_kind="review", excerpt="loud") is FindingKind.INFERENCE


async def test_verify_results_reports_gaps_and_blocks_when_empty() -> None:
    async def gate(**facts: object) -> VerifyResultsOut:
        return await ENGINE.decide(
            Purpose.VERIFY_RESULTS, _in(**facts), VerifyResultsOut, make_ctx()
        )

    ok = await gate(expected=["a"], results=[{"name": "a", "status": "ok"}])
    assert ok.gate.status.value == "passed" and ok.problems == []
    weak = await gate(expected=["a", "b"], results=[{"name": "a", "status": "unverified"}])
    assert weak.gate.status.value == "partial" and len(weak.problems) == 2
    none = await gate(expected=["a"], results=[])
    assert none.gate.status.value == "blocked"


def test_every_purpose_has_a_rule_and_a_schema() -> None:
    for purpose in Purpose:
        REGISTRY.get(purpose)
        assert purpose in OUTPUT_SCHEMAS
