"""Gates for the research agent. Pure functions; import harness_sdk only.

A gate sees which artifacts exist and whether each is current. It cannot read content, so each
phase's skill is what makes the content right; the gate makes sure it ran, is current and is saved.
"""

import json

from harness_sdk.gates import GateInput, GateResult, GateStatus

SCOPE_FIELDS = ("segment", "geography", "boundary")


def _need(gate_input: GateInput, kinds: tuple[str, ...], pending_ok: bool = False) -> GateResult:
    """PASSED when every kind has a current artifact; otherwise BLOCKED (or PARTIAL if asking)."""
    missing: list[str] = []
    stale: list[str] = []
    for kind in kinds:
        saved = [a for a in gate_input.artifacts if a.kind == kind]
        if not saved:
            missing.append(kind)
        elif not any(a.current for a in saved):
            stale.append(kind)
    if not missing and not stale:
        return GateResult(status=GateStatus.PASSED)
    if pending_ok and any(s.status == "waiting" for s in gate_input.steps):
        return GateResult(status=GateStatus.PARTIAL, reason="a question to the user is pending")
    parts = [f"missing: {', '.join(missing)}"] if missing else []
    parts += [f"stale: {', '.join(stale)}"] if stale else []
    return GateResult(status=GateStatus.BLOCKED, reason="; ".join(parts))


def _unknown_scope_fields(content: str) -> list[str]:
    """The scope fields the saved scope does not state (all of them if it cannot be read)."""
    try:
        scope = json.loads(content)
    except ValueError:
        return list(SCOPE_FIELDS)
    if not isinstance(scope, dict):
        return list(SCOPE_FIELDS)
    return [
        f
        for f in SCOPE_FIELDS
        if not isinstance(scope.get(f), dict) or scope[f].get("state") != "known"  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
    ]


def scope_gate(gate_input: GateInput) -> GateResult:
    """Segment, geography and boundary known in the latest current scope, or a question is
    pending (the run is then partial, and the question is asked)."""
    found = _need(gate_input, ("research-scope",), pending_ok=True)
    if found.status is not GateStatus.PASSED:
        return found
    latest = max(
        (a for a in gate_input.artifacts if a.kind == "research-scope" and a.current),
        key=lambda a: a.version,
    )
    unknown = _unknown_scope_fields(latest.content)
    if not unknown:
        return found
    reason = f"scope not known yet: {', '.join(unknown)}"
    if any(s.status == "waiting" for s in gate_input.steps):
        return GateResult(status=GateStatus.PARTIAL, reason=f"{reason}; a question is pending")
    return GateResult(status=GateStatus.BLOCKED, reason=reason)


def discover_gate(gate_input: GateInput) -> GateResult:
    """Unique companies and manual alternatives listed, duplicates merged."""
    return _need(gate_input, ("competitor-leads", "company-list"))


def check_gate(gate_input: GateInput) -> GateResult:
    """Each company has a fetched page or is marked unverified (the page-check artifact)."""
    return _need(gate_input, ("page-check",))


def voice_gate(gate_input: GateInput) -> GateResult:
    """Review and keyword findings saved with source ids, dates, geography and units."""
    return _need(gate_input, ("voice-of-customer",))


def synthesize_gate(gate_input: GateInput) -> GateResult:
    """Typed findings and the matrix saved (each cell an excerpt or Unknown; conflicts kept)."""
    return _need(gate_input, ("typed-findings", "competitor-matrix"))


def publish_gate(gate_input: GateInput) -> GateResult:
    """The experiment is saved; its thresholds are labelled proposals by the skill."""
    return _need(gate_input, ("experiment",))
