"""REF27: the reference scripts pass their contracts on the demo story; the loaders read them."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from tests.support import ALICE, BOB, make_ctx
from tests.unit.ref27.story import Story
from tests.unit.ref27.support import LEGAL, NOBODY, SKILLS, checked, checker_for, skill_of

from harness.adapters.memory import MemoryArtifactStore
from harness.adapters.plugins.agents import YamlAgentRegistry
from harness.adapters.plugins.skills import PluginSkills
from harness.api.wiring import BACKEND
from harness.core.loop.contract_ground import EvidenceLookup
from harness.core.loop.contract_rules import RULES
from harness.core.loop.step_checks import CheckFailure, NoChecks
from harness.domain.errors import ManifestInvalid
from harness.domain.results import CodeRunResult, Skill
from harness.domain.types import CodeRunStatus

SKILL_NAMES = sorted(p.name for p in (BACKEND / "skills").iterdir() if (p / "SKILL.md").is_file())
# Skills the demo story does not reach; the next test runs their scripts on their own.
OFF_STORY = {"request-handoff", "partial-result-report", "demo-echo"}
NO_ARTIFACT = {
    "cite-excerpt", "explain-change", "legal-boundary-check", "merge-and-verify",
    "write-subagent-brief",
}  # fmt: skip


def test_every_skill_that_saves_an_artifact_declares_outputs() -> None:
    declared = {n for n in SKILL_NAMES if SKILLS.load(n).outputs}
    assert declared == set(SKILL_NAMES) - NO_ARTIFACT


def test_every_declared_rule_exists_and_every_path_is_valid() -> None:
    for name in SKILL_NAMES:
        for contract in SKILLS.load(name).outputs:
            assert contract.kind
            for rule in contract.rules:
                assert rule.name in RULES, f"{name}: unknown rule {rule.name}"


def test_both_loaders_read_the_same_outputs() -> None:
    registry = YamlAgentRegistry(BACKEND / "agents", BACKEND / "skills")
    plugin = PluginSkills(BACKEND / "skills", registry)
    for name in ("build-competitor-matrix", "recommend-next-action", "scope-research"):
        assert plugin.load(name).outputs == SKILLS.load(name).outputs != []


def _write_skill(root: Path, extra: str) -> None:
    folder = root / "tiny"
    (folder / "scripts").mkdir(parents=True)
    (folder / "scripts" / "run.py").write_text("print('hi')\n")
    (folder / "SKILL.md").write_text(
        f"---\nname: tiny\nmetadata:\n  version: '1'\ndescription: d\ntools: []\n{extra}---\nbody\n"
    )


def test_a_skill_without_outputs_still_loads(tmp_path: Path) -> None:
    _write_skill(tmp_path, "")
    skill = SKILLS.__class__(tmp_path).load("tiny")
    assert skill.outputs == []
    assert NoChecks().outputs_brief(skill) == ""


def test_a_bad_outputs_block_is_a_manifest_error(tmp_path: Path) -> None:
    _write_skill(tmp_path, "outputs:\n  - {fields: [a]}\n")  # no kind
    with pytest.raises(ManifestInvalid):
        SKILLS.__class__(tmp_path).load("tiny")
    assert yaml.safe_load("outputs: []") == {"outputs": []}


async def test_every_reference_script_passes_its_contract_on_the_demo_story(story: Story) -> None:
    ran = {r.skill for r in story.runs}
    assert ran == {n for n in SKILL_NAMES if SKILLS.load(n).outputs} - OFF_STORY
    for item in story.runs:
        skill = SKILLS.load(item.skill)
        checker = checker_for(story, story.chat.stack.artifacts)  # type: ignore[arg-type]
        failures = await checker.check(make_ctx(), skill, item.run)
        assert failures == [], f"{item.skill}: {[f.detail for f in failures]}"


async def test_a_run_that_saved_nothing_fails_on_the_missing_kind(story: Story) -> None:
    skill = skill_of("build-competitor-matrix")
    empty = CodeRunResult(code_hash="h", status=CodeRunStatus.OK, calls=[])
    out = await checker_for(story, MemoryArtifactStore()).check(make_ctx(), skill, empty)
    assert [f.check for f in out] == ["contract.missing_kind"]
    assert "competitor-matrix" in out[0].detail


async def test_a_run_that_did_not_finish_is_not_content_checked(story: Story) -> None:
    skill = skill_of("build-competitor-matrix")
    failed = CodeRunResult(code_hash="h", status=CodeRunStatus.FAILED, calls=[], error="boom")
    assert await checker_for(story, MemoryArtifactStore()).check(make_ctx(), skill, failed) == []


async def test_grounding_rejects_a_made_up_source_and_excerpt_id(story: Story) -> None:
    def invent(body: dict[str, object]) -> None:
        row = body["rows"][0]  # type: ignore[index]
        row["price"]["source_id"] = "src_made_up"  # type: ignore[index]
        row["product"]["excerpt_id"] = "exc_made_up"  # type: ignore[index]

    out = await checked(story, "build-competitor-matrix", invent)
    details = [f.detail for f in out if f.check == "contract.unknown_source"]
    assert any("src_made_up" in d and "price" in d for d in details)
    assert any("exc_made_up" in d and "product" in d for d in details)
    assert all("Veltrix" in d for d in details)  # each detail names its row


async def test_evidence_lookups_are_scoped_to_the_user(story: Story) -> None:
    source = next(s for s in await story.evidence.list_sources(ALICE))
    mine = EvidenceLookup(story.evidence, ALICE, [])
    theirs = EvidenceLookup(story.evidence, BOB, [])
    assert await mine.source_problem(source.source_id) is None
    assert "not a source fetched for this user" in str(
        await theirs.source_problem(source.source_id)
    )
    out = await checked(story, "build-competitor-matrix", user=BOB)
    assert [f.check for f in out] == ["contract.missing_kind"]  # BOB cannot see ALICE's artifact


async def test_a_failed_page_cannot_be_cited_as_a_source(story: Story) -> None:
    from harness.domain.records import SourceRecord
    from harness.domain.types import FetchStatus, Unverified

    await story.evidence.put_source(
        SourceRecord(
            source_id="src_failed",
            user_id=ALICE,
            url="https://example.test/x",
            content_hash="h",
            fetch_status=FetchStatus.FAILED,
            fetched_at=Unverified(reason="fetch failed"),
        )
    )
    problem = await EvidenceLookup(story.evidence, ALICE, []).source_problem("src_failed")
    assert problem is not None and "failed to fetch" in problem


def _skill_with(name: str) -> Skill:
    return SKILLS.load(name)


def test_outputs_brief_names_kind_fields_and_the_citation_rule() -> None:
    brief = checker_brief("build-competitor-matrix")
    assert "`competitor-matrix` (JSON object) with columns, rows, sources" in brief
    assert "state=excerpt needs value, excerpt, excerpt_id, source_id, result_id" in brief
    assert "state=unverified needs reason" in brief
    assert "Rule: rows[].company has no repeats" in brief
    assert "cites an excerpt_id or source_id" in brief
    assert len(brief.splitlines()) <= 14  # short enough for a step brief


def test_outputs_brief_for_recommendations_lists_the_allowed_actions() -> None:
    brief = checker_brief("recommend-next-action")
    assert "`recommendations` (JSON object) with recommendations, unverified_publications" in brief
    assert "recommendations[].action is one of counsel_review, more_evidence, deprioritise" in brief
    assert "one row for each invention in the intake records" in brief


def test_outputs_brief_is_empty_without_a_contract() -> None:
    assert checker_brief("cite-excerpt") == ""


def checker_brief(name: str) -> str:
    from harness.adapters.memory import MemoryEvidenceStore
    from harness.core.loop.step_checks import ContractChecker

    checker = ContractChecker(MemoryArtifactStore(), MemoryEvidenceStore(), LEGAL, NOBODY)
    return checker.outputs_brief(_skill_with(name))


async def test_no_checks_adds_nothing_and_fails_nothing() -> None:
    skill = skill_of("build-competitor-matrix")
    empty = CodeRunResult(code_hash="h", status=CodeRunStatus.OK, calls=[])
    assert await NoChecks().check(make_ctx(), skill, empty) == []
    assert CheckFailure("a", "b") == CheckFailure("a", "b")


def test_the_architecture_table_lists_the_declared_outputs() -> None:
    from tests.unit.ref27.outputs_table import outputs_table

    doc = (BACKEND.parent / "docs" / "architecture.md").read_text()
    assert outputs_table() in doc
