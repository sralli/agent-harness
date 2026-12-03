"""type_finding and verify_results.

type_finding facts: `source_kind` (pricing_page, vendor_page, review, keyword, snippet or other)
and `excerpt` (the supporting text). No excerpt, or a search snippet, is `unknown`: a snippet
never supports a claim. A pricing page states a fact; a vendor page states a vendor claim; a
review or keyword result is an inference, because reviews do not prove demand.

verify_results facts: `expected` (names that must have results) and `results` (a list of
`{"name": str, "status": str}`; status `unverified` or `failed` is a gap).
"""

from __future__ import annotations

from typing import Any

from harness.adapters.models.fake_rules.facts import rows, strings
from harness.domain.context import StepContext
from harness.domain.results import ModelInputs

_KIND_BY_SOURCE = {
    "pricing_page": "fact",
    "vendor_page": "vendor_claim",
    "review": "inference",
    "keyword": "inference",
}


def type_finding_rule(inputs: ModelInputs, ctx: StepContext) -> dict[str, Any]:  # Any: JSON answer
    source = str(inputs.facts.get("source_kind", "other"))
    excerpt = str(inputs.facts.get("excerpt", "")).strip()
    if not excerpt:
        return {"kind": "unknown", "rationale": "no supporting excerpt was given"}
    if source == "snippet":
        return {"kind": "unknown", "rationale": "a search snippet is a lead, not evidence"}
    kind = _KIND_BY_SOURCE.get(source)
    if kind is None:
        return {"kind": "unknown", "rationale": f"source kind {source!r} is not recognised"}
    return {"kind": kind, "rationale": f"excerpt from a {source.replace('_', ' ')}"}


def verify_results_rule(
    inputs: ModelInputs, ctx: StepContext
) -> dict[str, Any]:  # Any: JSON answer
    expected = strings(inputs.facts.get("expected"))
    status = {str(r.get("name")): str(r.get("status")) for r in rows(inputs.facts.get("results"))}
    absent = [n for n in expected if n not in status]
    weak = [n for n in expected if status.get(n) in ("unverified", "failed")]
    problems = [f"{n}: no result" for n in absent] + [f"{n}: {status[n]}" for n in weak]
    if absent and not status:
        gate = {"status": "blocked", "reason": "no results at all: " + ", ".join(absent)}
    elif problems:
        gate = {"status": "partial", "reason": "; ".join(problems)}
    else:
        gate = {"status": "passed", "reason": ""}
    return {"gate": gate, "problems": problems}
