"""REF11: the one label map turns kinds, contents and tool calls into plain names."""

from __future__ import annotations

import json

from harness.domain.labels import (
    SUMMARY_MAX,
    args_summary,
    artifact_label,
    call_outcome,
    humanize,
    skill_label,
)
from harness.domain.types import ToolOutcome


def test_a_form_is_named_by_template_and_invention() -> None:
    body = json.dumps({"form": "disclosure_form:INV-1", "fields": {"title": "x", "claims": "y"}})
    label = artifact_label("form", body)
    assert label.name == "Disclosure form · INV-1"
    assert label.detail == "2 fields filled"


def test_a_packet_counts_fields_by_status_across_its_forms() -> None:
    body = json.dumps(
        {
            "candidate": "INV-1",
            "forms": [
                {"form": "a", "fields": {"f1": "complete", "f2": "missing", "f3": "needs_counsel"}},
                {"form": "b", "fields": {"f4": "complete"}},
            ],
        }
    )
    label = artifact_label("counsel_packet", body)
    assert label.name == "Counsel packet · INV-1"
    assert label.detail == "4 fields: 2 complete, 1 missing, 1 need counsel"
    assert label.field_counts is not None and label.field_counts.missing == 1


def test_matrix_selection_and_experiment_have_plain_names() -> None:
    matrix = json.dumps({"columns": ["a", "b"], "rows": [{}] * 5, "sources": []})
    assert artifact_label("competitor-matrix", matrix).detail == "5 companies by 2 features"
    assert artifact_label("selection", json.dumps({"candidates": ["INV-1", "INV-4"]})).detail == (
        "INV-1, INV-4"
    )
    assert artifact_label("experiment", "{}").name == "Proposed customer test"
    assert artifact_label("invention-record-inv-2", "{}").name == "Invention record · INV-2"


def test_an_unknown_kind_and_bad_content_fall_back_without_inventing() -> None:
    label = artifact_label("some_new-kind", "not json")
    assert (label.name, label.detail, label.field_counts) == ("Some new kind", "", None)
    assert humanize("") == ""


def test_skill_labels_come_from_one_map() -> None:
    assert skill_label("find-competitors@1") == "Found competitors"
    assert skill_label("brand-new-skill@2") == "Brand new skill"
    assert skill_label(None) is None


def test_field_checks_name_the_inventions_they_cover() -> None:
    body = json.dumps({"INV-4": {"fields": {"title": "complete"}}, "INV-1": {"fields": {}}})
    assert artifact_label("field-validation", body).name == "Field checks · INV-1, INV-4"
    assert artifact_label("field-validation", "{}").name == "Field checks"


def test_args_summary_is_one_short_line_without_secrets_or_bulk() -> None:
    line = args_summary({"url": "https://a.example/p", "api_key": "sk-123", "content": "long" * 99})
    assert line == "url=https://a.example/p"
    long = args_summary({"query": "x" * 200})
    assert len(long) == SUMMARY_MAX and long.endswith("...")
    assert args_summary({"ids": [1, 2, 3]}) == "ids=[3]"


def test_args_summary_hides_token_like_values_and_stays_one_line() -> None:
    url = args_summary({"url": "https://a.example/p?id=7&api_key=abc123&token=zzz9&page=2"})
    assert "abc123" not in url and "zzz9" not in url and "id=7" in url and "page=2" in url
    assert "sk-live-abcdef123" not in args_summary({"query": "use sk-live-abcdef123 here"})
    blob = "QUJDREVGR0hJSktMTU5PUFFSU1RVVldYWVowMTIzNDU2Nzg5"
    assert blob not in args_summary({"query": f"a {blob}"})
    assert "\n" not in args_summary({"query": "line one\nline two"})
    assert args_summary({"id": "art_9b3580fa81cecd10"}) == "id=art_9b3580fa81cecd10"


def test_outcomes_collapse_to_four_words() -> None:
    assert call_outcome(ToolOutcome.OK) == "ok"
    assert call_outcome(ToolOutcome.APPROVAL_REQUIRED) == "ok"
    assert call_outcome(ToolOutcome.DENIED) == "denied"
    assert call_outcome(ToolOutcome.BUDGET_EXHAUSTED) == "limit"
    assert call_outcome(ToolOutcome.TIMEOUT) == "failed"
