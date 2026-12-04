"""REF27: one failing artifact for each contract rule (the passing ones are the story test)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import pytest
from tests.unit.ref27.story import Story
from tests.unit.ref27.support import Json, checked

type Mutate = Callable[[Json], None]


@dataclass(frozen=True)
class Case:
    id: str
    skill: str
    mutate: Mutate
    check: str  # the failure's check name
    says: tuple[str, ...]  # words the detail must contain: the kind, the item and the fix
    kind: str | None = None  # the artifact kind to change when the skill saves several


def first(items: list[Json], where: Callable[[Json], bool]) -> Json:
    return next(i for i in items if where(i))


def set_at(path: list[str | int], value: Json) -> Mutate:
    def apply(body: Json) -> None:
        node = body
        for step in path[:-1]:
            node = node[step]
        node[path[-1]] = value

    return apply


def drop(key: str) -> Mutate:
    return lambda body: body.pop(key)


def many(*steps: Mutate) -> Mutate:
    def apply(body: Json) -> None:
        for step in steps:
            step(body)

    return apply


def fact(body: Json) -> Json:
    return first(body["findings"], lambda f: f["kind"] == "fact")


def inference(body: Json) -> Json:
    return first(body["findings"], lambda f: f["kind"] == "inference")


def not_found_cell(body: Json) -> Json:
    for row in body["rows"]:
        for cell in row["cells"].values():
            if cell["state"] == "not_found_in_text_reviewed":
                return cell
    raise AssertionError("the story has no not_found cell")


def duplicate_row(key: str) -> Mutate:
    return lambda body: body[key].append(dict(body[key][0]))


def unverified_without_a_failed_source(body: Json) -> None:
    body["sources"] = [s for s in body["sources"] if s["status"] != "unverified"]
    body["rows"][0]["price"] = {"state": "unverified", "reason": "fetch failed"}


def a_designed_experiment_loses_its_measure(body: Json) -> None:
    assert isinstance(body["design"], str)  # the story's reviews support a design
    body.pop("measure")


def a_form_field_is_empty(body: Json) -> None:
    body["fields"]["title"] = ""


def a_blocker_is_hidden(body: Json) -> None:
    inv = first(list(body.values()), lambda v: v["readiness"] == "draft")
    inv["readiness"] = "ready"


def a_listed_blocker_is_wrong(body: Json) -> None:
    inv = first(list(body.values()), lambda v: v["blockers"])
    inv["blockers"] = []


def a_field_status_is_blank(body: Json) -> None:
    inv = next(iter(body.values()))
    inv["fields"][next(iter(inv["fields"]))] = ""


def a_recommendation_is_dropped(body: Json) -> None:
    body["recommendations"].pop()


def a_failed_fetch_but_counsel_review(body: Json) -> None:
    body["unverified_publications"] = ["PUB-X"]
    body["recommendations"][0]["action"] = "counsel_review"


CASES = [
    Case(
        "matrix-cell-without-excerpt",
        "build-competitor-matrix",
        set_at(["rows", 1, "claim"], {"state": "excerpt"}),
        "contract.missing_key",
        ("competitor-matrix", "rows[", "claim", "excerpt_id", "unverified"),
    ),
    Case(
        "matrix-unknown-state",
        "build-competitor-matrix",
        set_at(["rows", 0, "price", "state"], "maybe"),
        "contract.state",
        ("competitor-matrix", "price", "maybe", "excerpt"),
    ),
    Case(
        "matrix-changed-quote",
        "build-competitor-matrix",
        set_at(["rows", 0, "price", "excerpt"], "Price: free"),
        "contract.unknown_source",
        ("price", "different quote"),
    ),
    Case(
        "matrix-repeated-company",
        "build-competitor-matrix",
        duplicate_row("rows"),
        "contract.rule.unique",
        ("rows[", "repeats"),
    ),
    Case(
        "matrix-unverified-without-failed-page",
        "build-competitor-matrix",
        unverified_without_a_failed_source,
        "contract.rule.unverified_cells_have_source",
        ("price", "failed to fetch"),
    ),
    Case(
        "matrix-missing-sources",
        "build-competitor-matrix",
        drop("sources"),
        "contract.missing_field",
        ("competitor-matrix", "'sources'"),
    ),
    Case(
        "findings-fact-without-excerpt",
        "type-findings",
        lambda b: fact(b).pop("excerpt_id"),
        "contract.missing_key",
        ("typed-findings", "excerpt_id", "unverified"),
    ),
    Case(
        "findings-made-up-source",
        "type-findings",
        lambda b: fact(b).update(source_id="src_nope"),
        "contract.unknown_source",
        ("src_nope", "typed-findings"),
    ),
    Case(
        "findings-unknown-without-reason",
        "type-findings",
        lambda b: b["findings"].append({"company": "Acme", "field": "price", "kind": "unknown"}),
        "contract.missing_key",
        ("Acme", "reason"),
    ),
    Case(
        "findings-legal-view",
        "type-findings",
        lambda b: inference(b).update(note="The design would infringe the cited claim."),
        "contract.rule.no_legal_words",
        ("would infringe", "counsel"),
    ),
    Case(
        "findings-bare-unverified-marker",
        "type-findings",
        lambda b: b["findings"].append(
            {"kind": "unverified", "company": "A", "field": "f", "result_id": "r", "reason": ""}
        ),
        "contract.marker_reason",
        ("unverified", "why"),
    ),
    Case(
        "page-check-status-lies",
        "check-pages",
        lambda b: b[0].update(
            status="verified" if b[0]["status"] == "unverified" else "unverified"
        ),
        "contract.rule.company_status_from_pages",
        ("page-check", "status"),
    ),
    Case(
        "page-check-verified-without-source",
        "check-pages",
        lambda b: first(b[0]["pages"], lambda p: p["status"] == "verified").pop("source_id"),
        "contract.missing_key",
        ("page-check", "source_id"),
    ),
    Case(
        "leads-snippet-as-evidence",
        "find-competitors",
        lambda b: b[0].update(evidence="snippet"),
        "contract.rule.enum",
        ("evidence", "none"),
    ),
    Case(
        "company-list-repeat",
        "resolve-companies",
        duplicate_row("companies"),
        "contract.rule.unique",
        ("companies[", "repeats"),
    ),
    Case(
        "voice-finding-without-ids",
        "voice-of-customer",
        lambda b: b["review_findings"][0].pop("review_ids"),
        "contract.missing_key",
        ("voice-of-customer", "review_ids"),
    ),
    Case(
        "voice-keyword-without-unit",
        "voice-of-customer",
        lambda b: b["keyword_findings"][0].pop("unit"),
        "contract.missing_key",
        ("keyword_findings[", "unit"),
    ),
    Case(
        "voice-legal-view",
        "voice-of-customer",
        lambda b: b["review_findings"][0].update(summary="The sensor is patentable."),
        "contract.rule.no_legal_words",
        ("patentable",),
    ),
    Case(
        "experiment-result-not-proposal",
        "propose-experiment",
        set_at(["label"], "result"),
        "contract.rule.enum",
        ("experiment", "proposal"),
    ),
    Case(
        "experiment-thresholds-not-labelled",
        "propose-experiment",
        set_at(["thresholds_are"], "measured"),
        "contract.rule.contains",
        ("thresholds_are", "proposal"),
    ),
    Case(
        "experiment-without-reading-rules",
        "propose-experiment",
        a_designed_experiment_loses_its_measure,
        "contract.rule.experiment_reading_rules",
        ("measure",),
    ),
    Case(
        "experiment-legal-view",
        "propose-experiment",
        set_at(["hypothesis"], "The product is not patentable."),
        "contract.rule.no_legal_words",
        ("hypothesis", "not patentable"),
    ),
    Case(
        "gap-question-answered",
        "gap-questions",
        lambda b: b["questions"][0]["answer"].update(kind="known"),
        "contract.rule.enum",
        ("answer.kind", "unknown"),
    ),
    Case(
        "intake-title-missing",
        "invention-intake",
        lambda b: b.pop("title"),
        "contract.missing_field",
        ("invention-record-inv-", "'title'"),
    ),
    Case(
        "intake-unknown-without-reason",
        "invention-intake",
        set_at(["problem"], {"kind": "unknown"}),
        "contract.marker_reason",
        ("problem", "why"),
    ),
    Case(
        "prior-art-unverified-without-reason",
        "prior-art-search",
        lambda b: b["families"][0]["members"].append(
            {"publication_id": "P1", "family_id": "F1", "fetched": {"kind": "unverified"}}
        ),
        "contract.missing_key",
        ("P1", "fetched.reason"),
    ),
    Case(
        "prior-art-member-without-claims",
        "prior-art-search",
        lambda b: first(b["families"][0]["members"], lambda m: "title" in m).pop(
            "independent_claims"
        ),
        "contract.missing_key",
        ("independent_claims",),
    ),
    Case(
        "feature-cell-without-scope",
        "feature-matrix",
        lambda b: not_found_cell(b).pop("scope"),
        "contract.missing_key",
        ("scope", "feature"),
    ),
    Case(
        "feature-cell-bad-state",
        "feature-matrix",
        lambda b: not_found_cell(b).update(state="absent"),
        "contract.state",
        ("absent",),
    ),
    Case(
        "recommendation-bad-action",
        "recommend-next-action",
        set_at(["recommendations", 0, "action"], "send_to_counsel"),
        "contract.rule.enum",
        ("action", "counsel_review, more_evidence, deprioritise"),
    ),
    Case(
        "recommendation-without-cite",
        "recommend-next-action",
        set_at(["recommendations", 0, "cites"], []),
        "contract.missing_key",
        ("cites",),
    ),
    Case(
        "recommendation-cite-without-version",
        "recommend-next-action",
        set_at(["recommendations", 0, "cites"], ["notes/inv-1"]),
        "contract.rule.pattern",
        ("id@version",),
    ),
    Case(
        "recommendation-dropped",
        "recommend-next-action",
        a_recommendation_is_dropped,
        "contract.rule.covers_intake",
        ("no recommendation for INV-",),
    ),
    Case(
        "recommendation-repeated",
        "recommend-next-action",
        lambda b: b["recommendations"].append(dict(b["recommendations"][0])),
        "contract.rule.unique",
        ("repeats",),
    ),
    Case(
        "recommendation-failed-fetch-read-as-clear",
        "recommend-next-action",
        a_failed_fetch_but_counsel_review,
        "contract.rule.unverified_means_more_evidence",
        ("more_evidence",),
    ),
    Case(
        "recommendation-legal-view",
        "recommend-next-action",
        lambda b: b["recommendations"][0]["tradeoffs"].append("It is novel and free to launch."),
        "contract.rule.no_legal_words",
        ("legal view", "counsel"),
    ),
    Case(
        "selection-empty",
        "fill-disclosure-forms",
        set_at(["candidates"], []),
        "contract.rule.min_items",
        ("candidates",),
        kind="selection",
    ),
    Case(
        "form-field-empty-string",
        "fill-disclosure-forms",
        a_form_field_is_empty,
        "contract.rule.no_empty_strings",
        ("fields.title", "empty string"),
        kind="form",
    ),
    Case(
        "validation-readiness-lies",
        "validate-fields",
        a_blocker_is_hidden,
        "contract.rule.readiness_from_fields",
        ("readiness", "draft"),
    ),
    Case(
        "validation-blockers-wrong",
        "validate-fields",
        a_listed_blocker_is_wrong,
        "contract.rule.readiness_from_fields",
        ("blockers",),
    ),
    Case(
        "validation-blank-status",
        "validate-fields",
        a_field_status_is_blank,
        "contract.rule.enum",
        ("fields.", "complete, missing, needs_counsel"),
    ),
    Case(
        "packet-readiness-lies",
        "build-counsel-packet",
        lambda b: b.update(readiness="ready" if b["readiness"] != "ready" else "draft"),
        "contract.rule.readiness_from_fields",
        ("readiness",),
    ),
    Case(
        "scope-guessed-field",
        "scope-research",
        set_at(["segment"], {"state": "guess"}),
        "contract.state",
        ("segment", "guess"),
    ),
    Case(
        "scope-known-without-value",
        "scope-research",
        set_at(["segment"], {"state": "known"}),
        "contract.missing_key",
        ("segment", "value"),
    ),
]


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.id)
async def test_a_broken_artifact_fails_with_a_line_the_model_can_act_on(
    story: Story, case: Case
) -> None:
    out = await checked(story, case.skill, case.mutate, case.kind)
    hits = [f for f in out if f.check == case.check]
    assert hits, f"expected {case.check}, got {[(f.check, f.detail) for f in out]}"
    assert any(all(w in f.detail for w in case.says) for f in hits), [f.detail for f in hits]
    assert all("\n" not in f.detail for f in out)  # one line each


async def test_the_unchanged_artifacts_pass(story: Story) -> None:
    for case in CASES:
        assert await checked(story, case.skill, None, case.kind) == [], case.id
