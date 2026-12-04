"""REF21: every run writes real documents from stored records, in files and over the API.

Assertions read stored artifacts and the Markdown text; every number, quote and source in a
document must trace to a saved artifact.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
from tests.support import ALICE, BOB
from tests.unit.test_chat_endpoint import Chat
from tests.unit.test_recheck_command import THREAD, named, started

from harness.api.documents.landscape import LandscapeBuilder
from harness.api.documents.md import SourceList, with_markers
from harness.api.documents.memo import CAVEAT
from harness.api.documents.models import KIND, DocumentBody
from harness.api.documents.narrative import Narrative, validated_narrative
from harness.api.report_models import ReportFinding, ReportSource
from harness.api.report_records import RunRecords
from harness.api.wiring import build_chat
from harness.domain.decisions import ReportOut
from harness.domain.types import ArtifactStatus

LEGAL = re.compile(r"patentab|infring|freedom to operate", re.IGNORECASE)
RESEARCH = "Research who already solves room occupancy sensing."


async def documents(chat: Chat) -> dict[str, list[Any]]:
    """slug -> every saved version of that document, oldest first."""
    found: dict[str, list[Any]] = {}
    for row in sorted(await chat.stack.artifacts.list_for_user(ALICE), key=lambda r: r.version):
        if row.kind == KIND:
            slug = DocumentBody.model_validate_json(row.content).header.slug
            found.setdefault(slug, []).append(row)
    return found


def text_of(row: Any) -> str:
    return DocumentBody.model_validate_json(row.content).markdown


async def saved_text(chat: Chat) -> str:
    """Everything the documents may quote: the content of every non-document artifact."""
    rows = await chat.stack.artifacts.list_for_user(ALICE)
    return "\n".join(r.content for r in rows if r.kind != KIND)


def section(markdown: str, heading: str) -> str:
    return markdown.split(f"## {heading}", 1)[1].split("\n## ", 1)[0]


@pytest.fixture
async def research() -> tuple[Chat, str]:
    chat = Chat()
    events = await chat.say("t-r", RESEARCH)
    assert named(events, "document.ready")
    return chat, text_of((await documents(chat))["competitor-landscape"][-1])


@pytest.mark.asyncio
async def test_the_landscape_traces_every_quote_number_and_source_to_a_record(
    research: tuple[Chat, str],
) -> None:
    chat, md = research
    saved = await saved_text(chat)
    quotes = re.findall(r"^> “(.+?)”", md, re.MULTILINE)
    assert len(quotes) >= 8
    for quote in quotes:
        assert quote.rstrip("…") in saved or quote.rstrip("…")[:60] in saved, quote
    for price in re.findall(r"\$\d+(?: per sensor per month)?|GBP \d+", md):
        assert price in saved, price
    ids = re.findall(r"^\d+\. .*?, id (\S+?),", md, re.MULTILINE)
    assert len(ids) == len(set(ids)) and ids
    for ident in ids:
        assert ident in saved, ident
    sources = section(md, "Sources")
    marks = {int(n) for n in re.findall(r"\[(\d+)\]", md.split("\n## Sources", 1)[0])}
    listed = {int(n) for n in re.findall(r"^(\d+)\. ", sources, re.MULTILINE)}
    assert marks == listed  # every [n] points at a numbered source and none is left over


@pytest.mark.asyncio
async def test_the_landscape_keeps_the_conflict_and_marks_what_it_does_not_know(
    research: tuple[Chat, str],
) -> None:
    _, md = research
    conflict = section(md, "Conflicts kept side by side")
    assert (
        "$4 per sensor per month" in conflict and "$6 per sensor per month, minimum 20" in conflict
    )
    assert "Neither is picked" in conflict
    quillon = next(line for line in md.splitlines() if line.startswith("| Quillon"))
    assert "Unverified" in quillon and "None" in quillon.rsplit("|", 2)[-2]  # no source, no figure
    assert "Unknown (volume not reported" in section(md, "Search interest")
    assert "searches per month" in section(md, "Search interest")
    assert "small sample" in section(md, "What customers complain about").lower()
    assert "19 unique reviews" in section(md, "What customers complain about")
    assert "nothing was measured" in section(md, "Proposed customer test")


@pytest.mark.asyncio
async def test_the_memo_has_a_section_per_invention_and_no_legal_view() -> None:
    chat = Chat()
    await chat.say("t-p", "Review our patent disclosures: which deserve counsel review?")
    memo = text_of((await documents(chat))["invention-review-memo"][-1])
    for inv in ("INV-1", "INV-2", "INV-3", "INV-4"):
        assert f"\n## {inv} " in memo
    assert memo.count("**Next action:") == 4
    assert "Reuse is not proof of novelty" in memo
    assert "business prioritisation" in memo and CAVEAT in memo
    assert not LEGAL.search(memo.replace(CAVEAT, ""))
    assert "What new evidence would change the call" in memo
    saved = await saved_text(chat)
    for pub in set(re.findall(r"SYN-[A-Z]{2}-\d{7}", memo)):
        assert pub in saved
    assert "None saved yet." in memo


@pytest.mark.asyncio
async def test_the_packet_lists_every_field_with_its_status_and_the_open_questions() -> None:
    chat = Chat()
    await started(chat)
    docs = await documents(chat)
    assert set(docs) == {
        "invention-review-memo", "counsel-packet-INV-1", "counsel-packet-INV-4",
    }  # fmt: skip
    memo = text_of(docs["invention-review-memo"][-1])
    assert "Your selection:" not in memo  # the heading says it; the list follows
    assert "- [Counsel packet INV-1]" in memo and "- [Counsel packet INV-4]" in memo
    packet = text_of(docs["counsel-packet-INV-4"][-1])
    assert "not filing approval" in packet
    assert re.search(r"\| Technical explanation \| Missing: .* \| Missing \|", packet)
    assert re.search(r"\| Contributors \| Tobias Quenby .* \| Needs counsel \|", packet)
    assert "Packet version 1. Readiness: Draft" in packet
    assert "D-3 | 2026-05-20" in packet  # the disclosure history as recorded
    assert "Interval step rule is not written down" in section(packet, "Open questions for counsel")


@pytest.mark.asyncio
async def test_documents_carry_their_sources_and_a_change_marks_them_stale() -> None:
    chat = Chat()
    await started(chat)
    rows = await chat.stack.artifacts.list_for_user(ALICE)
    by_id = {(r.artifact_id, r.version): r for r in rows}
    doc = (await documents(chat))["counsel-packet-INV-1"][0]
    kinds = {by_id[(i.id, i.version)].kind for i in doc.inputs if hasattr(i, "version")}
    assert kinds == {"counsel_packet", "form", "invention-record-inv-1"}
    await chat.say(THREAD, "apply the change files")
    stale = {
        slug: [r.status for r in versions] for slug, versions in (await documents(chat)).items()
    }
    assert stale["counsel-packet-INV-1"] == [ArtifactStatus.STALE]
    assert stale["invention-review-memo"][-1] is ArtifactStatus.STALE
    assert stale["counsel-packet-INV-4"] == [ArtifactStatus.CURRENT]  # the change did not touch it


@pytest.mark.asyncio
async def test_a_recheck_rebuilds_only_the_documents_of_the_affected_inventions() -> None:
    chat = Chat()
    research_events = await chat.say(THREAD, RESEARCH)  # one thread: the landscape sits beside them
    await started(chat)
    landscape = (await documents(chat))["competitor-landscape"]
    inv4_before = (await documents(chat))["counsel-packet-INV-4"]
    await chat.say(THREAD, "apply the change files")
    events = await chat.say(THREAD, "/recheck")
    ready = {e["value"]["artifact_id"]: e["value"] for e in named(events, "document.ready")}
    docs = await documents(chat)
    assert [r.version for r in docs["counsel-packet-INV-1"]] == [1, 2]
    assert docs["counsel-packet-INV-1"][-1].status is ArtifactStatus.CURRENT
    assert docs["invention-review-memo"][-1].status is ArtifactStatus.CURRENT
    assert docs["counsel-packet-INV-4"] == inv4_before  # same version, same row
    assert docs["competitor-landscape"] == landscape and research_events
    names = {v["filename"] for v in ready.values()}
    assert "counsel-packet-INV-1-v2.md" in names and not any("INV-4" in n for n in names)
    packet = text_of(docs["counsel-packet-INV-1"][-1])
    assert "P-5" in section(packet, "Open questions for counsel")  # the contribution question
    memo = text_of(docs["invention-review-memo"][-1])
    assert "**Next action: more evidence first.**" in section(memo, "INV-1 Self-calibration")
    again = await chat.say(THREAD, "/recheck")
    assert not named(again, "document.ready")  # nothing stale: nothing rebuilt


@pytest.mark.asyncio
async def test_each_document_is_written_as_a_file_in_the_users_folder(tmp_path: Path) -> None:
    chat = Chat()
    await chat.say("t-r", RESEARCH)
    row = (await documents(chat))["competitor-landscape"][-1]
    folder = tmp_path / "outputs" / str(ALICE) / row.artifact_id
    assert (folder / "competitor-landscape-v1.md").read_text(encoding="utf-8") == text_of(row)
    assert not (tmp_path / "outputs" / str(BOB)).exists()


@pytest.mark.asyncio
async def test_download_returns_markdown_to_its_owner_only() -> None:
    chat = Chat()
    await started(chat)
    await chat.say(THREAD, "apply the change files")
    await chat.say(THREAD, "/recheck")
    docs = await documents(chat)
    packet = docs["counsel-packet-INV-1"]
    first = await chat.http.get(f"/artifacts/{packet[0].artifact_id}/download?version=1")
    assert first.status_code == 200
    assert first.headers["content-type"].startswith("text/markdown")
    assert 'filename="counsel-packet-INV-1-v1.md"' in first.headers["content-disposition"]
    assert first.text == text_of(packet[0])
    newest = await chat.http.get(f"/artifacts/{packet[0].artifact_id}/download")
    assert 'filename="counsel-packet-INV-1-v2.md"' in newest.headers["content-disposition"]
    assert newest.text == text_of(packet[1]) != first.text
    memo = docs["invention-review-memo"][-1]
    named_memo = await chat.http.get(f"/artifacts/{memo.artifact_id}/download")
    assert f"invention-review-memo-v{memo.version}.md" in named_memo.headers["content-disposition"]
    chat.user = BOB  # another user: a missing document looks the same
    assert (await chat.http.get(f"/artifacts/{packet[0].artifact_id}/download")).status_code == 404
    chat.user = ALICE
    other = next(r for r in await chat.stack.artifacts.list_for_user(ALICE) if r.kind == "form")
    assert (await chat.http.get(f"/artifacts/{other.artifact_id}/download")).status_code == 404
    assert (await chat.http.get("/artifacts/doc_missing/download")).status_code == 404
    assert (
        await chat.http.get(f"/artifacts/{packet[0].artifact_id}/download?version=9")
    ).status_code == 404


FINDINGS = [
    ReportFinding(
        id="F1",
        text="Prices differ",
        kind="conflict",
        sources=[ReportSource(id="src_a", label="A page", excerpt="Price: $4")],
    )
]


def test_the_models_paragraphs_are_checked_like_the_overview() -> None:
    ok = ReportOut(
        overview="x",
        summary="Prices differ [F1] [3].",
        meaning="A [1] link [x](https://e.example).",
        mentions=["F1"],
    )
    got = validated_narrative(ok, FINDINGS, "research")
    assert got.summary == "Prices differ [F1]."  # a typed [n] is not ours
    assert got.meaning == "A link x."  # no link survives
    unknown = ReportOut(overview="x", summary="See F9 for more.", meaning="Fine.", mentions=[])
    got = validated_narrative(unknown, FINDINGS, "research")
    assert got.summary is None and got.meaning == "Fine."  # an id nobody gave: dropped
    legal = ReportOut(overview="x", summary="This is patentable.", meaning="Counsel next.")
    got = validated_narrative(legal, FINDINGS, "patent")
    assert got.summary is None and got.meaning == "Counsel next."
    assert validated_narrative(legal, FINDINGS, "research").summary == "This is patentable."
    assert validated_narrative(ReportOut(overview="x"), FINDINGS, "research") == Narrative(
        None, None, {"F1": ["src_a"]}
    )


def test_a_finding_id_in_a_paragraph_becomes_the_documents_own_source_marker() -> None:
    sources = SourceList()
    sources.mark("src_a", "A page")
    sources.mark("src_b", "B page")
    out = with_markers("Prices differ [F1], see F2.", {"F1": ["src_b", "src_missing"]}, sources)
    assert out == "Prices differ [2], see."
    assert with_markers("Alone [F3].", {}, sources) == "Alone."


@pytest.mark.asyncio
async def test_without_model_words_the_document_uses_its_own_text() -> None:
    chat = Chat()
    await chat.say("t-r", RESEARCH)
    rows = await chat.stack.artifacts.list_for_user(ALICE)
    refs = [f"{r.artifact_id}@{r.version}" for r in rows if r.kind not in ("run-report", KIND)]
    records = await RunRecords.load(chat.stack.artifacts, ALICE, refs)
    plain = LandscapeBuilder(records, None).build().markdown
    assert "5 competitors were compared" in plain and "Model words" not in plain
    said = LandscapeBuilder(records, Narrative(summary="Model words [F1].", cites={"F1": []}))
    assert "Model words." in said.build().markdown
    saved = text_of((await documents(chat))["competitor-landscape"][-1])
    assert "Companies already selling it" in saved  # the fake model's checked paragraph, as saved


async def written_in(mode: str, monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    real = build_chat
    monkeypatch.setattr(
        "tests.unit.test_chat_endpoint.build_chat",
        lambda model, _env, *a, **k: real(model, {"HARNESS_EXECUTION_MODE": mode}, *a, **k),
    )
    chat = Chat()
    await chat.say("t-m", RESEARCH)
    await started(chat, "t-m")
    modes: set[str] = set()
    for run in await chat.stack.runs.list_for_thread(ALICE, "t-m"):
        for step in await chat.stack.steps.list_for_run(ALICE, run.run_id):
            if step.skill:
                modes.add(step.mode.value)
    assert modes == {mode}
    return {slug: text_of(rows[-1]) for slug, rows in (await documents(chat)).items()}


@pytest.mark.asyncio
async def test_code_mode_and_tool_mode_write_the_same_documents(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    code = await written_in("code", monkeypatch)
    tools = await written_in("tools", monkeypatch)
    assert set(code) == {
        "competitor-landscape", "invention-review-memo",
        "counsel-packet-INV-1", "counsel-packet-INV-4",
    }  # fmt: skip
    assert code == tools  # the documents come from stored records, whichever mode made them


@pytest.mark.asyncio
async def test_a_change_tells_the_tracker_which_documents_went_stale() -> None:
    chat = Chat()
    await started(chat)
    changed = await chat.say(THREAD, "apply the change files")
    told = {e["value"]["artifact_id"] for e in named(changed, "artifact.stale")}
    docs = await documents(chat)
    for slug in ("invention-review-memo", "counsel-packet-INV-1"):
        assert docs[slug][-1].artifact_id in told  # the card's chip can follow the status
    assert docs["counsel-packet-INV-4"][-1].artifact_id not in told  # the change did not touch it
