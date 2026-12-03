"""Explain what changed between two versions of a record, field by field."""

import json

from harness_sdk import finish

UNKNOWN = "Unknown"


def explain(
    old: dict[str, object], new: dict[str, object], causes: dict[str, str]
) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for field in sorted(set(old) | set(new)):
        before = old.get(field, UNKNOWN)
        after = new.get(field, UNKNOWN)
        if field in old and field in new and before == after:
            continue
        rows.append(
            {
                "field": field,
                "old": before,
                "new": after,
                "changed_by": causes.get(field, UNKNOWN),
            }
        )
    return rows


def result_text(rows: list[dict[str, object]]) -> str:
    return json.dumps(rows, sort_keys=True, default=str)


def run(old: dict[str, object], new: dict[str, object], causes: dict[str, str]) -> None:
    finish(result_text(explain(old, new, causes)))
