"""Merge sub-agent results. Keep conflicts; mark items with no excerpt as unverified."""

import json
from typing import NotRequired, TypedDict

from harness_sdk import finish


class SubResult(TypedDict):
    key: str
    value: str
    excerpt_id: NotRequired[str]  # empty or missing means no evidence
    source: NotRequired[str]  # which sub-agent produced it


def merge(results: list[SubResult]) -> dict[str, object]:
    by_key: dict[str, list[SubResult]] = {}
    for r in results:
        by_key.setdefault(r["key"], []).append(r)
    merged: list[dict[str, object]] = []
    for key in sorted(by_key):
        group = by_key[key]
        values = sorted({r["value"] for r in group})
        evidence = sorted({e for r in group if (e := r.get("excerpt_id"))})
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


def run(results: list[SubResult]) -> None:
    finish(result_text(merge(results)))
