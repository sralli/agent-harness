"""Gates for the patent agent. Pure functions; import harness_sdk only.

A gate sees which artifacts exist and whether each is current; it cannot read content. Each phase's
skill makes the content right (and computes readiness in code); the gate makes sure the work ran,
is current and is saved. A packet that stays a draft is reported by the packet skill, not forced.
"""

from harness_sdk.gates import GateInput, GateResult, GateStatus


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


def intake_gate(gate_input: GateInput) -> GateResult:
    """Four candidates extracted; missing detail asked, never invented."""
    kinds = tuple(f"invention-record-inv-{n}" for n in range(1, 5)) + ("gap-questions",)
    return _need(gate_input, kinds, pending_ok=True)


def prior_art_gate(gate_input: GateInput) -> GateResult:
    """Publications fetched with independent claims; families grouped."""
    return _need(gate_input, ("prior-art-families",))


def compare_gate(gate_input: GateInput) -> GateResult:
    """Each cell disclosed, not found in text reviewed (with scope), or unclear."""
    return _need(gate_input, ("feature-matrix",))


def recommend_gate(gate_input: GateInput) -> GateResult:
    """One action per candidate with tradeoffs; research cited by id@version."""
    return _need(gate_input, ("recommendations",))


def select_gate(gate_input: GateInput) -> GateResult:
    """The selection is saved as a versioned record, or the question is pending."""
    return _need(gate_input, ("selection",), pending_ok=True)


def prepare_gate(gate_input: GateInput) -> GateResult:
    """Both forms filled per selected candidate; each field validated."""
    return _need(gate_input, ("form", "field-validation"))


def packet_gate(gate_input: GateInput) -> GateResult:
    """A packet is saved with a new version; readiness was computed in code, never forced."""
    return _need(gate_input, ("counsel_packet",))


def handoff_gate(gate_input: GateInput) -> GateResult:
    """A send was requested: its approval is pending (a waiting step) or the request was saved."""
    if any(s.status == "waiting" for s in gate_input.steps):
        return GateResult(status=GateStatus.PASSED)
    if any(a.kind == "handoff-request" and a.current for a in gate_input.artifacts):
        return GateResult(status=GateStatus.PASSED)
    return GateResult(
        status=GateStatus.BLOCKED,
        reason="no send was requested: every packet is a draft or none was given",
    )
