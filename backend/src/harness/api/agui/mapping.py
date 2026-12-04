"""Pure mapping from harness records and events to AG-UI events (architecture section 10)."""

from __future__ import annotations

from typing import Any

from ag_ui.core import CustomEvent, StateDeltaEvent, StateSnapshotEvent

from harness.domain.labels import skill_label, skill_present
from harness.domain.records import StepRecord
from harness.domain.results import HarnessEvent


def step_view(step: StepRecord) -> dict[str, Any]:  # Any: JSON for the tracker
    """What the tracker shows for one step."""
    return {
        **step.model_dump(mode="json", exclude={"user_id"}),
        "label": skill_label(step.skill),
        "present": skill_present(step.skill),
    }


def _pointer(token: str) -> str:
    """Escape one JSON Pointer token (RFC 6901)."""
    return token.replace("~", "~0").replace("/", "~1")


def steps_state(steps: list[StepRecord]) -> dict[str, Any]:  # Any: JSON state
    return {"steps": {s.step_id: step_view(s) for s in steps}}


def snapshot(steps: list[StepRecord]) -> StateSnapshotEvent:
    return StateSnapshotEvent(snapshot=steps_state(steps))


def delta(before: list[StepRecord], after: list[StepRecord]) -> StateDeltaEvent | None:
    """JSON Patch from `before` to `after`; None when nothing changed. Steps are only added
    or replaced, never removed (the step table is append-only)."""
    old = {s.step_id: step_view(s) for s in before}
    ops: list[dict[str, Any]] = []  # Any: JSON Patch ops
    for step in after:
        view = step_view(step)
        if step.step_id not in old:
            ops.append({"op": "add", "path": f"/steps/{_pointer(step.step_id)}", "value": view})
        elif old[step.step_id] != view:
            ops.append({"op": "replace", "path": f"/steps/{_pointer(step.step_id)}", "value": view})
    return StateDeltaEvent.model_validate({"type": "STATE_DELTA", "delta": ops}) if ops else None


def custom(event: HarnessEvent) -> CustomEvent:
    return CustomEvent(
        name=event.kind.value,
        value={"run_id": event.run_id, "at": event.at.isoformat(), **event.payload},
    )
