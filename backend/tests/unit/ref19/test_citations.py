"""REF19: the model's finding ids become numbered markers that name stored findings only."""

from __future__ import annotations

from harness.api.report_models import ReportFinding, ReportSource
from harness.api.report_text import numbered


def _finding(fid: str, *source_ids: str) -> ReportFinding:
    sources = [ReportSource(id=s, label=s, excerpt="x") for s in source_ids]
    return ReportFinding(id=fid, text=f"{fid} text", kind="fact", sources=sources)


FINDINGS = [_finding("F1", "src_aa"), _finding("F2", "src_bb"), _finding("F3")]


def test_markers_are_numbered_in_order_of_first_use() -> None:
    text, cites = numbered("Prices differ [F2]. Veltrix is cheaper [F1] and clear [F2].", FINDINGS)
    assert text == "Prices differ [1]. Veltrix is cheaper [2] and clear [1]."
    assert [(c.n, c.finding_id) for c in cites] == [(1, "F2"), (2, "F1")]


def test_a_source_id_points_at_the_finding_that_rests_on_it_and_is_never_shown() -> None:
    text, cites = numbered("The page says so [src_aa], see also src_bb.", FINDINGS)
    assert "src_" not in text and text == "The page says so [1], see also [2]."
    assert [c.finding_id for c in cites] == ["F1", "F2"]


def test_a_publication_number_in_the_text_stays_unless_it_is_in_brackets() -> None:
    findings = [*FINDINGS, _finding("F4", "SYN-US-1100001")]
    text, _ = numbered("SYN-US-1100001 has two status records [F4].", findings)
    assert text == "SYN-US-1100001 has two status records [1]."


def test_an_id_that_names_no_finding_is_dropped_not_shown() -> None:
    text, cites = numbered("Odd claim [F9].", FINDINGS)
    assert text == "Odd claim." and cites == []


def test_several_ids_in_one_bracket_become_adjacent_markers() -> None:
    text, cites = numbered("Both agree [F1, F3].", FINDINGS)
    assert text == "Both agree [1][2]." and len(cites) == 2
