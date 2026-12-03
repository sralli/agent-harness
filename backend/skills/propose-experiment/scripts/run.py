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


def top_theme(rows: list[Row]) -> str:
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
    return max(counts, key=lambda t: (counts[t], t))


def main() -> None:
    theme = top_theme(list(reviews.query("")["items"]))
    experiment: Row = {
        "label": "proposal",
        "design": f"Ask {PROPOSED_MIN_RESPONSES} facility managers to rank {theme} against price.",
        "thresholds": {"proposed_min_responses": PROPOSED_MIN_RESPONSES},
        "thresholds_are": "proposed, not measured",
    }
    ref = artifacts.save(kind="experiment", content=json.dumps(experiment, sort_keys=True))
    finish(json.dumps({**experiment, "artifact": f"{ref['artifact_id']}@{ref['version']}"}))


if __name__ == "__main__":
    main()
