"""Merge sub-agent results. Keep conflicts; mark items with no excerpt as unverified."""

import json

from harness_sdk import finish


def merge(results: list[dict[str, str]]) -> dict[str, object]:
    """Each result: {"key", "value", "excerpt_id" (may be empty), "from"}."""
    by_key: dict[str, list[dict[str, str]]] = {}
    for r in results:
        by_key.setdefault(r["key"], []).append(r)
    merged: list[dict[str, object]] = []
    for key in sorted(by_key):
        group = by_key[key]
        values = sorted({r["value"] for r in group})
        evidence = sorted({r["excerpt_id"] for r in group if r.get("excerpt_id")})
        merged.append(
            {
                "key": key,
                "values": values,
                "conflict": len(values) > 1,
                "excerpt_ids": evidence,
                "status": "verified" if evidence else "unverified",
            }
        )
    return {
        "items": merged,
        "conflicts": [m["key"] for m in merged if m["conflict"]],
        "unverified": [m["key"] for m in merged if m["status"] == "unverified"],
    }


def result_text(res: dict[str, object]) -> str:
    return json.dumps(res, sort_keys=True)


def run(results: list[dict[str, str]]) -> None:
    finish(result_text(merge(results)))
