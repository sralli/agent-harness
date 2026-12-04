"""REF22: the documents show what a reader needs to decide, and keep outside words in their place.

Assertions read stored records and the Markdown text built from them.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from uuid import UUID

import pytest
from tests.support import ALICE
from tests.unit.ref21.test_documents import RESEARCH, documents, section, text_of
from tests.unit.test_chat_endpoint import Chat
from tests.unit.test_recheck_command import THREAD, started

from harness.api.documents.files import OutputWriter
from harness.api.documents.md import as_recorded, inert, phrase, upper_first
from harness.api.documents.narrative import checked
from harness.api.report_text import LEGAL_WORDS
from harness.domain.errors import PermissionDenied
from harness.domain.types import VersionRef

BACKEND = Path(__file__).resolve().parents[3]


@pytest.fixture
async def patent() -> tuple[Chat, str]:
    chat = Chat()
    await started(chat)
    return chat, text_of((await documents(chat))["invention-review-memo"][-1])


async def kept(chat: Chat, kind: str) -> list[dict[str, object]]:
    rows = await chat.stack.artifacts.list_for_user(ALICE)
    return [json.loads(r.content) for r in rows if r.kind == kind]


@pytest.mark.asyncio
async def test_business_priority_is_read_from_the_venture_records_and_shown(
    patent: tuple[Chat, str],
) -> None:
    chat, memo = patent
    given = json.loads((BACKEND / "fixtures/venture/priorities.json").read_text())["priorities"]
    for rec in given:
        (record,) = await kept(chat, f"invention-record-{rec['invention_id'].lower()}")
        saved = record["business_priority"]
        assert isinstance(saved, dict)
        assert (saved["rank"], saved["reason"], saved["of"]) == (
            rec["business_rank"], rec["reason"], len(given),
        )  # fmt: skip
        inv = section(memo, f"{rec['invention_id']} ")
        assert f"**Business priority:** rank {rec['business_rank']} of 4: {rec['reason']}" in inv
    table = section(memo, "Recommendations")
    assert "Business priority" in table
    assert re.search(r"\| INV-1 \| Counsel review \| 1 of 4 \|", table)
    assert re.search(r"\| INV-2 \| Deprioritise \| 4 of 4 \|", table)


@pytest.mark.asyncio
async def test_public_disclosures_are_shown_as_recorded_without_date_arithmetic(
    patent: tuple[Chat, str],
) -> None:
    _, memo = patent
    one = section(memo, "INV-1 ")
    assert "D-2, 2025-12-18, customer demo (public, no NDA)" in one
    assert "Demo showed auto-aligned room outline after two days" in one
    three = section(memo, "INV-3 ")
    assert "D-1, 2026-02-02, conference talk (public)" in three
    assert "No public disclosure is recorded" in section(memo, "INV-2 ")
    assert "Recorded as not public: D-3" in section(memo, "INV-4 ")
    assert "year after" not in memo.lower() and "2026-12-18" not in memo


@pytest.mark.asyncio
async def test_a_packet_does_not_repeat_the_year_sentence_either() -> None:
    chat = Chat()
    await started(chat)
    packet = text_of((await documents(chat))["counsel-packet-INV-1"][-1])
    assert "D-2 | 2025-12-18" in packet and "year after" not in packet.lower()
    assert as_recorded("Shown. One year after this date is 2026-12-18.") == "Shown."


@pytest.mark.asyncio
async def test_the_reason_for_more_evidence_is_in_words_not_a_rule_number(
    patent: tuple[Chat, str],
) -> None:
    chat, memo = patent
    assert "see rule" not in memo
    why = section(memo, "INV-3 ").split("Why:")[1].splitlines()[0]
    assert "a public conference talk is recorded and 2 of 3 features overlap SYN-FAM-C" in why
    (recs,) = await kept(chat, "recommendations")
    by = {r["candidate"]: r for r in recs["recommendations"]}  # type: ignore[index]
    assert by["INV-3"]["rule"] == 2  # the rule number stays in the record, out of the words
    assert "outside counsel" not in memo
    assert "earlier or wider than recorded" in section(memo, "INV-1 ")


@pytest.mark.asyncio
async def test_every_family_is_listed_with_each_status_as_stated_and_conflicts_with_sources(
    patent: tuple[Chat, str],
) -> None:
    chat, memo = patent
    families = section(memo, "All families reviewed")
    for fam in ("SYN-FAM-A", "SYN-FAM-B", "SYN-FAM-C", "SYN-FAM-D"):
        assert fam in families
    assert "SYN-US-1100001" in families and "SYN-EP-1100002" in families
    assert "Abandoned (SYNTHETIC Register A, as of 2026-08-01)" in families
    assert "Application pending (SYNTHETIC Publication page, as of 2024-03-14)" in families
    assert "Expired (fee not paid)" in families and "Granted" in families
    row = next(line for line in families.splitlines() if "SYN-US-1100001" in line)
    assert "Records disagree" in row and re.search(r"\[\d+\]", row.rsplit("|", 2)[-2])
    assert "https://patents.example/SYN-US-1100001" in memo


@pytest.mark.asyncio
async def test_the_memo_reads_as_a_client_document(patent: tuple[Chat, str]) -> None:
    chat, memo = patent
    selection = section(memo, "Your selection")
    docs = await documents(chat)
    for inv in ("INV-1", "INV-4"):
        row = docs[f"counsel-packet-{inv}"][-1]
        assert f"[Counsel packet {inv}](#document-{row.artifact_id}@{row.version})" in selection
    assert memo.count("**Research outputs used:**") == 1
    assert memo.index("**Research outputs used:**") < memo.index("## INV-1 ")
    for line in section(memo, "INV-1 ").splitlines():
        if line.startswith("| ") and "---" not in line and "Feature" not in line:
            assert line[2].isupper(), line  # a feature row starts with a capital
    four = section(memo, "INV-4 ")
    assert "Unknown" not in four.split("**Public")[0].split("| Feature")[1]  # no missing rows
    assert "**Missing information:**" in four
    assert "Interval step rule: not written down (ask Tobias Quenby)" in four
    built = section(memo, "Built from")
    assert re.search(r"Recommendations \(art_[0-9a-f]+@1\)", built)


@pytest.mark.asyncio
async def test_the_landscape_states_its_scope_and_a_test_a_person_can_run() -> None:
    chat = Chat()
    await chat.say("t-r", RESEARCH)
    md = text_of((await documents(chat))["competitor-landscape"][-1])
    scope = section(md, "Scope")
    assert "Segment: office buildings" in scope and "Geography: US, UK" in scope
    assert "Research boundary:" in scope
    quillon = next(line for line in md.splitlines() if line.startswith("| Quillon"))
    assert "HTTP 503" not in quillon and quillon.count("Unverified, see Unknowns") == 4
    assert md.count("HTTP 503") == 1 and "HTTP 503" in section(md, "Unknowns")
    assert "Gaps nobody fills" not in md and "No page states it" not in md
    test = section(md, "Proposed customer test")
    for label in ("Hypothesis", "What is measured", "Counts as support", "evidence against"):
        assert label in test
    assert "10 (a proposal)" in test and "nothing was measured" in test
    assert re.search(r"Proposed customer test \(art_[0-9a-f]+@1\)", section(md, "Built from"))
    assert "R-13 repeats R-04" in md  # an id keeps its capital


def test_the_models_paragraph_cannot_change_the_documents_structure() -> None:
    hostile = "Prices differ.\n## Sources\n1. invented\n> quote\n- item"
    got = checked(hostile, [], set(), "research")
    assert got is not None and "\n" not in got
    assert inert("\n## Sources\n1. invented") == "\\## Sources 1. invented"
    for lead in ("# a", "> a", "- a", "* a", "+ a", "1. a", "2) a"):
        assert inert(lead).startswith("\\"), lead
    assert inert("Plain words stay") == "Plain words stay"


def test_a_model_paragraph_with_a_legal_reading_is_rejected_for_patent() -> None:
    for text in (
        "This design is novel.",
        "The idea is not obvious.",
        "There is an inventive step.",
        "The deadline is in March.",
        "Mind the grace period.",
        "File by March.",
        "File before the talk.",
        "The invention is patentable.",
        "It would infringe the family.",
        "We have freedom to operate.",
        "The priority date matters.",
    ):
        assert LEGAL_WORDS.search(text), text
        assert checked(text, [], set(), "patent") is None, text
        assert checked(text, [], set(), "research") == text
    assert checked("INV-1 ranks first on business value.", [], set(), "patent") is not None
    for ordinary in (  # words a good overview uses: a vendor claim, the independent claims reviewed
        "Veltrix makes a vendor claim about accuracy.",
        "Only the independent claims of each publication were reviewed.",
        "The claims chart lists five features.",
        "There is an obvious gap in the notes.",
        "A novel sensor layout is described in the note.",
    ):
        assert not LEGAL_WORDS.search(ordinary), ordinary


def test_only_the_first_letter_is_raised() -> None:
    assert upper_first("r-04 repeats R-13") == "R-04 repeats R-13"
    assert upper_first("") == ""
    assert phrase("the radar runs a check;") == "The radar runs a check"


def test_a_file_stays_under_the_output_folder_and_threads_do_not_share_one(tmp_path: Path) -> None:
    writer = OutputWriter(tmp_path / "out")
    user = UUID(int=7)
    first = writer.write(user, "doc_a", "landscape-v1.md", "one")
    second = writer.write(user, "doc_b", "landscape-v1.md", "two")
    assert first != second and first.read_text() == "one" and second.read_text() == "two"
    for hostile in ("../../../escape-v1.md", "/etc/escape-v1.md", "..\\..\\x/../../../y.md"):
        with pytest.raises(PermissionDenied):
            writer.write(user, "doc_a", hostile, "x")
    assert not (tmp_path / "escape-v1.md").exists()
    with pytest.raises(PermissionDenied):
        writer.write(user, "../../other", "a-v1.md", "x")


@pytest.mark.asyncio
async def test_a_packet_lists_the_counsel_questions_it_used_among_its_inputs() -> None:
    chat = Chat()
    await started(chat)
    await chat.say(THREAD, "apply the change files")
    await chat.say(THREAD, "/recheck")
    rows = {(r.artifact_id, r.version): r for r in await chat.stack.artifacts.list_for_user(ALICE)}
    docs = await documents(chat)

    def inputs(slug: str) -> set[str]:
        row = docs[slug][-1]
        return {rows[(i.id, i.version)].kind for i in row.inputs if isinstance(i, VersionRef)}

    assert "counsel-questions" in inputs("counsel-packet-INV-1")
    assert "counsel-questions" not in inputs("counsel-packet-INV-4")
    packet = text_of(docs["counsel-packet-INV-1"][-1])
    assert "P-5" in section(packet, "Open questions for counsel")
    assert (
        "Counsel question (art_" in section(packet, "Built from") or "Counsel question (" in packet
    )
