"""propose-experiment: one experiment; thresholds are proposals, never measured values."""

import json
from typing import Any

from harness_sdk import artifacts, finish, reviews

type Row = dict[str, Any]  # Any: JSON rows from the tools

THEME_TERMS = {
    "install time": ("install", "setup", "calibration"),
    "battery life": ("battery",),
    "overlap accuracy": ("counts double", "overlap"),
}
PROPOSED_MIN_RESPONSES = 10


def top_theme(rows: list[Row]) -> str | None:
    """The most-cited theme, or None when no review supports any theme."""
    seen: set[tuple[str, str, str]] = set()
    counts = {theme: 0 for theme in THEME_TERMS}
    for r in sorted(rows, key=lambda r: str(r["review_id"])):
        key = (str(r["product"]), str(r["date"]), str(r["text"]))
        if key in seen:
            continue
        seen.add(key)
        for theme, terms in THEME_TERMS.items():
            if any(t in str(r["text"]).lower() for t in terms):
                counts[theme] += 1
    best = max(counts, key=lambda t: (counts[t], t))
    return best if counts[best] > 0 else None


def main() -> None:
    theme = top_theme(list(reviews.query("")["items"]))
    design: Row | str = (
        {"kind": "unknown", "reason": "no review theme supports an experiment"}
        if theme is None
        else f"Ask {PROPOSED_MIN_RESPONSES} facility managers to rank {theme} against price."
    )
    experiment: Row = {
        "label": "proposal",
        "design": design,
        "thresholds": {"proposed_min_responses": PROPOSED_MIN_RESPONSES},
        "thresholds_are": "a proposal; nothing measured yet",
    }
    if theme is not None:  # the test's reading rules, all proposals: nothing was measured
        experiment |= {
            "hypothesis": f"Facility managers weigh {theme} above price when they pick a sensor.",
            "measure": f"The rank each facility manager gives {theme} and price (1 is highest).",
            "support_if": f"More than half of the responses rank {theme} above price.",
            "against_if": f"More than half of the responses rank price above {theme}.",
            "otherwise": "Any other split is inconclusive; it does not support either reading.",
        }
    ref = artifacts.save(kind="experiment", content=json.dumps(experiment, sort_keys=True))
    finish(json.dumps({**experiment, "artifact": f"{ref['artifact_id']}@{ref['version']}"}))


if __name__ == "__main__":
    main()
