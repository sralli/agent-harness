import pytest
from harness_sdk.gates import GateResult, GateStatus
from pydantic import TypeAdapter, ValidationError
from tests.support import ALICE, T0, make_ctx

from harness.domain.context import CallSite
from harness.domain.decisions import OUTPUT_SCHEMAS, NextActionDecision
from harness.domain.keys import model_call_key, tool_call_key
from harness.domain.loop import AskUser, RunSkill, SpawnChecks, SubagentBrief, TurnAction
from harness.domain.records import ArtifactRecord
from harness.domain.results import Limits, ModelInputs
from harness.domain.tools import CATALOG
from harness.domain.types import (
    ArtifactStatus,
    Known,
    Maybe,
    Purpose,
    StepStatus,
    Unknown,
    Unverified,
    VersionRef,
)


def test_step_status_values_are_fixed() -> None:
    assert {s.value for s in StepStatus} == {
        "done",
        "running",
        "blocked",
        "stale",
        "waiting",
        "partial",
        "failed",
    }


def test_maybe_round_trips_each_kind() -> None:
    adapter = TypeAdapter(Maybe[int])
    for value in (
        Known(value=3),
        Unknown(reason="not in notes"),
        Unverified(reason="fetch failed"),
    ):
        assert adapter.validate_python(value.model_dump()) == value


def test_unknown_is_not_zero() -> None:
    parsed = TypeAdapter(Maybe[int]).validate_python({"kind": "unknown"})
    assert not isinstance(parsed, Known)


def test_step_context_is_immutable() -> None:
    with pytest.raises(ValidationError):
        make_ctx().attempt = 2  # type: ignore[misc]


def test_crash_rerun_keeps_model_key_and_deliberate_retry_changes_it() -> None:
    inputs = ModelInputs(facts={"a": 1}, instructions="")
    first = model_call_key(make_ctx(), Purpose.ROUTE, inputs)
    assert model_call_key(make_ctx(), Purpose.ROUTE, inputs) == first
    assert model_call_key(make_ctx(attempt=2), Purpose.ROUTE, inputs) != first
    assert (
        model_call_key(make_ctx(), Purpose.ROUTE, inputs.model_copy(update={"facts": {}})) != first
    )


def test_tool_key_depends_on_call_site_and_args() -> None:
    a = tool_call_key(make_ctx(call_site=CallSite(code_hash="h", position=0)), "t", {"x": 1})
    b = tool_call_key(make_ctx(call_site=CallSite(code_hash="h", position=1)), "t", {"x": 1})
    c = tool_call_key(make_ctx(call_site=CallSite(code_hash="h", position=0)), "t", {"x": 2})
    assert len({a, b, c}) == 3
    assert a == tool_call_key(
        make_ctx(call_site=CallSite(code_hash="h", position=0)), "t", {"x": 1}
    )


def test_turn_action_union_round_trips() -> None:
    adapter = TypeAdapter[TurnAction](TurnAction)
    brief = SubagentBrief(
        subtask_id="s",
        objective="o",
        inputs=[VersionRef(id="a", version=1)],
        boundaries=[],
        acceptance=["x"],
        budget=Limits(),
        result_schema="SummarizeOut",
    )
    for action in (
        RunSkill(skill="s"),
        AskUser(question="q", options=[]),
        SpawnChecks(briefs=[brief]),
    ):
        assert adapter.validate_python(adapter.dump_python(action)) == action


def test_every_purpose_has_an_output_schema() -> None:
    assert set(OUTPUT_SCHEMAS) == set(Purpose)
    parsed = NextActionDecision.model_validate({"action": {"kind": "finish_phase", "phase": "p"}})
    assert parsed.action.kind == "finish_phase"


def test_gate_types_live_in_the_sdk() -> None:
    assert GateResult(status=GateStatus.BLOCKED, reason="no sources").status is GateStatus.BLOCKED


def test_stale_artifact_needs_a_reason_and_current_must_not_have_one() -> None:
    base = {
        "artifact_id": "a",
        "version": 1,
        "kind": "k",
        "user_id": ALICE,
        "content": "c",
        "content_hash": "h",
        "created_at": T0,
    }
    with pytest.raises(ValidationError):
        ArtifactRecord.model_validate(base | {"status": ArtifactStatus.STALE})
    with pytest.raises(ValidationError):
        ArtifactRecord.model_validate(base | {"stale_reason": "why"})
    ArtifactRecord.model_validate(base | {"status": "stale", "stale_reason": "input changed"})


def test_catalog_matches_architecture_tool_list() -> None:
    assert set(CATALOG) == {
        "docs.list",
        "docs.read",
        "products.search",
        "pages.fetch",
        "companies.resolve",
        "reviews.query",
        "keywords.query",
        "patents.search",
        "patents.fetch",
        "patents.family",
        "evidence.excerpt",
        "artifacts.save",
        "artifacts.get",
        "forms.fill",
        "forms.validate",
        "packets.build",
        "packets.request_send",
    }
    assert CATALOG["packets.request_send"].kind.value == "request"
    assert all(
        not s.safe_to_repeat
        for s in CATALOG.values()
        if s.kind.value != "read" and s.kind.value != "pure_helper"
    )
