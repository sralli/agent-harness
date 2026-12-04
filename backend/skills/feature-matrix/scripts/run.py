"""feature-matrix: feature x reference cells, never 'absent' without a scope."""

import json
import re
from typing import Any

from harness_sdk import artifacts, docs, finish, patents
from harness_sdk.client import ToolError
from harness_sdk.types import EntityRef

type Rec = dict[str, Any]  # Any: JSON records from tools and artifacts

STOP = {
    "which",
    "their",
    "there",
    "these",
    "those",
    "where",
    "while",
    "about",
    "after",
    "before",
    "each",
    "from",
    "into",
    "than",
    "that",
    "then",
    "with",
    "when",
    "only",
    "also",
    "every",
    "other",
    "least",
    "most",
    "using",
    "used",
    "the",
    "and",
    "are",
    "for",
    "its",
    "has",
    "have",
    "can",
    "per",
}
SCOPE_PARTS = "abstract and independent claims"


def stems(text: str) -> set[str]:
    return {w[:5] for w in re.findall(r"[a-z]{4,}", text.lower()) if w not in STOP}


def field(text: str, label: str) -> str | None:
    m = re.search(r"^" + label + r":\s*(.+)$", text, re.MULTILINE)
    return m.group(1).strip() if m else None


def sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.;])\s+", text) if len(s.strip()) > 15]


def parse_pub(text: str) -> Rec:
    family = re.search(r"^Family:\s*(.+)$", text, re.MULTILINE)
    abstract = re.search(r"^Abstract:\s*(.+)$", text, re.MULTILINE)
    claims_block = text.split("Independent claims:", 1)[1] if "Independent claims:" in text else ""
    claims = [c[2:].strip() for c in claims_block.splitlines() if c.startswith("- ")]
    return {
        "family": family.group(1).strip() if family else None,  # internal: item["family"] fills in
        "passages": ([abstract.group(1).strip()] if abstract else []) + claims,
    }


def missing_names(line: str) -> list[str]:
    head = re.split(r"\s+(?:is|are)\s+not\b", line)[0]
    return [
        re.sub(r"^the\s+", "", p.strip())
        for p in re.split(r"\s+and\s+(?=the\b)", head)
        if p.strip()
    ]


def cell(feature: str, refs: list[tuple[str, list[str]]], failed: list[str]) -> Rec:
    """Best passage over a family decides the cell. `failed`: its failed fetches."""
    if not refs:
        return {
            "state": "unverified",
            "excerpt": {
                "kind": "unverified",
                "reason": "no publication of this family was fetched",
            },
            "scope": {
                "publications": [],
                "parts_read": "nothing",
                "unverified_publications": failed,
            },
        }
    best, best_id, best_score = "", "", 0.0
    wanted = stems(feature)
    for ref_id, passages in refs:
        for passage in passages:
            score = len(wanted & stems(passage)) / max(len(wanted), 1)
            if score > best_score:
                best, best_id, best_score = passage, ref_id, score
    scope = {
        "publications": [r for r, _ in refs],
        "parts_read": SCOPE_PARTS,
        "unverified_publications": failed,
    }
    if best_score >= 0.5:
        return {
            "state": "disclosed",
            "excerpt": best,
            "excerpt_source": best_id,
            "overlap": round(best_score, 2),
        }
    if best_score >= 0.25:
        return {
            "state": "unclear",
            "excerpt": best,
            "excerpt_source": best_id,
            "overlap": round(best_score, 2),
            "scope": scope,
        }
    sampled = next(((r, p[-1]) for r, p in refs if p), None)
    sample_id = sampled[0] if sampled else refs[0][0]
    sample: str | Rec = (
        sampled[1]
        if sampled
        else {"kind": "unknown", "reason": "no passages were fetched for this family"}
    )
    return {
        "state": "not_found_in_text_reviewed",
        "excerpt": sample,
        "excerpt_role": "a sample of the text reviewed; it cannot show that something is absent",
        "excerpt_source": sample_id,
        "overlap": round(best_score, 2),
        "scope": scope,
    }


unverified: dict[str, list[str]] = {}  # failed fetches by family: never counted as absent
by_family: dict[str, list[tuple[str, list[str]]]] = {}
for item in patents.search(query="")["items"]:
    try:
        pub = parse_pub(patents.fetch(id=item["id"])["text"])
    except ToolError:
        unverified.setdefault(item["family"], []).append(item["id"])
        by_family.setdefault(item["family"], [])
        continue
    by_family.setdefault(pub["family"] or item["family"], []).append((item["id"], pub["passages"]))

note_ids = sorted(
    i["id"] for i in docs.list(query="engineering note")["items"] if i["id"].startswith("notes/")
)
rows: list[Rec] = []
for note_id in note_ids:
    text = docs.read(id=note_id)["text"]
    head = re.search(r"^#\s+(INV-\d+)\s", text, re.MULTILINE)
    mech = field(text, "Mechanism")
    if head is None or mech is None:
        continue
    inv = head.group(1)
    features: list[Rec] = [{"feature": s, "known": True} for s in sentences(mech)]
    for name in missing_names(field(text, "MISSING") or ""):
        features.append({"feature": name + ": Unknown", "known": False})
    missing_line = "MISSING: " + (field(text, "MISSING") or "")
    for feat in features:
        cells: Rec = {}
        for fam in sorted(by_family):
            if feat["known"]:
                cells[fam] = cell(feat["feature"], by_family[fam], unverified.get(fam, []))
            else:
                cells[fam] = {
                    "state": "unclear",
                    "excerpt": missing_line,
                    "excerpt_source": note_id,
                    "reason": "the invention's own detail is missing, so it was not compared",
                }
        rows.append({"invention_id": inv, "feature": feat["feature"], "cells": cells})

# lineage: the inventions compared and the publications actually fetched; a change reopens this
lineage: list[EntityRef] = [
    {"id": entity}
    for entity in sorted(
        {str(r["invention_id"]) for r in rows}
        | {pub_id for pubs in by_family.values() for pub_id, _ in pubs}
    )
]
ref = artifacts.save(
    kind="feature-matrix",
    content=json.dumps({"rows": rows, "unverified_publications": unverified}, sort_keys=True),
    inputs=lineage,
)
finish(
    json.dumps(
        {
            "artifact_id": ref["artifact_id"],
            "version": ref["version"],
            "rows": len(rows),
            "families": sorted(by_family),
            "unverified_publications": unverified,
        }
    )
)
