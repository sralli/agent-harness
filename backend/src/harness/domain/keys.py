"""Stable hashes and the two reuse keys. Pure functions: no clock, no randomness."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from harness.domain.context import StepContext
from harness.domain.results import ModelInputs
from harness.domain.types import Purpose


def stable_hash(value: object) -> str:  # any JSON-compatible value
    canonical = json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode()).hexdigest()


def inputs_hash(inputs: ModelInputs) -> str:
    return stable_hash(inputs.model_dump(mode="json"))


def model_call_key(ctx: StepContext, purpose: Purpose, inputs: ModelInputs) -> str:
    """(run, step, attempt, purpose, inputs). A crash rerun keeps `attempt`, so the key matches."""
    return stable_hash([ctx.run_id, ctx.step_id, ctx.attempt, purpose.value, inputs_hash(inputs)])


def tool_call_key(ctx: StepContext, tool: str, args: dict[str, Any]) -> str:  # Any: JSON args
    """(run, step, attempt, call site, tool, args). Same key means the same call."""
    site = [ctx.call_site.code_hash, ctx.call_site.position] if ctx.call_site else None
    return stable_hash([ctx.run_id, ctx.step_id, ctx.attempt, site, tool, stable_hash(args)])
