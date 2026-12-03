"""extract_invention: parse engineering notes into inventions.

Facts: `notes` (list of `{"id": str, "text": str}`). The heading `# INV-n Name (...)` gives the
name; `Mechanism:` gives the summary. A `MISSING:` line, an `Open point:` other than "none
recorded", and a required line that is absent each add one entry to `missing_details`. Nothing
is ever filled in.
"""

from __future__ import annotations

import re
from typing import Any

from harness.adapters.models.fake_rules.facts import rows
from harness.domain.context import StepContext
from harness.domain.results import ModelInputs

_HEADING = re.compile(r"^#\s+(INV-\d+)\s+(.+?)\s*(?:\(.*\))?\s*$", re.MULTILINE)
_REQUIRED = ("Problem", "Mechanism", "Alternatives tried", "Contributors")


def _line(text: str, label: str) -> str | None:
    found = re.search(rf"^{re.escape(label)}:\s*(.+)$", text, re.MULTILINE)
    return found.group(1).strip() if found else None


def _invention(text: str) -> dict[str, Any] | None:  # Any: JSON answer
    heading = _HEADING.search(text)
    if heading is None:
        return None
    missing = [
        f"{label}: not stated in the note" for label in _REQUIRED if _line(text, label) is None
    ]
    gap = _line(text, "MISSING")
    if gap:
        missing.append(gap)
    point = _line(text, "Open point")
    if point and point.rstrip(".").lower() != "none recorded":
        missing.append(point)
    summary = _line(text, "Mechanism") or "Unknown: the note gives no mechanism"
    return {
        "name": f"{heading.group(1)} {heading.group(2)}",
        "summary": summary,
        "missing_details": missing,
    }


def extract_invention_rule(
    inputs: ModelInputs, ctx: StepContext
) -> dict[str, Any]:  # Any: JSON answer
    found = [_invention(str(n.get("text", ""))) for n in rows(inputs.facts.get("notes"))]
    return {"inventions": [i for i in found if i is not None]}
