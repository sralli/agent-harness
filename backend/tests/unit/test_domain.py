import pytest
from pydantic import TypeAdapter, ValidationError

from harness.domain.context import StepContext
from harness.domain.tools import CATALOG
from harness.domain.types import Known, Maybe, StepStatus, Unknown, Unverified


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
    ctx = StepContext(user_id="u", run_id="r", step_id="s", agent="research")
    with pytest.raises(ValidationError):
        ctx.attempt = 2  # type: ignore[misc]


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
