"""Say what is missing from a result and why. Missing is never filled or counted as zero."""

import json

from harness_sdk import artifacts, finish


def report(expected: list[str], found: list[str], reasons: dict[str, str]) -> dict[str, object]:
    have = set(found)
    missing = [
        {"item": item, "reason": reasons.get(item, "Unknown")}
        for item in expected
        if item not in have
    ]
    if not missing:
        status = "complete"
    elif have & set(expected):
        status = "partial"
    else:
        status = "blocked"
    return {
        "status": status,
        "present": [item for item in expected if item in have],
        "missing": missing,
    }


def result_text(rep: dict[str, object]) -> str:
    return json.dumps(rep, sort_keys=True)


def run(expected: list[str], found: list[str], reasons: dict[str, str]) -> None:
    rep = report(expected, found, reasons)
    ref = artifacts.save(kind="partial-result-report", content=result_text(rep))
    finish(f"{rep['status']} {ref['artifact_id']}@{ref['version']}")
