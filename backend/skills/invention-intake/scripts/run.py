"""invention-intake: one invention-record artifact per engineering note."""

import json
import re
from typing import Any

from harness_sdk import artifacts, docs, finish

type Rec = dict[str, Any]  # Any: JSON records from tools and artifacts


def unknown(reason: str) -> Rec:
    return {"kind": "unknown", "reason": reason}


def field(text: str, label: str) -> str | None:
    m = re.search(r"^" + label + r":\s*(.+)$", text, re.MULTILINE)
    return m.group(1).strip() if m else None


def missing_fields(text: str) -> list[str]:
    """Names in a `MISSING:` line, e.g. 'the interval step rule and the threshold ... are not'."""
    line = field(text, "MISSING")
    if line is None:
        return []
    head = re.split(r"\s+(?:is|are)\s+not\b", line)[0]
    parts = re.split(r"\s+and\s+(?=the\b)", head)
    return [re.sub(r"^the\s+", "", p.strip()) for p in parts if p.strip()]


def business_priority(inv: str) -> Rec:
    """The venture's own rank and reason for one invention, as recorded."""
    found = next((p for p in priorities if p["invention_id"] == inv), None)
    if found is None:
        return unknown("no business priority is recorded for " + inv)
    return {
        "rank": found["business_rank"],
        "of": len(priorities),
        "reason": found["reason"],
        "source": "venture/priorities",
    }


def contributor_rows(names: list[str], people: list[Rec]) -> list[Rec]:
    by_name = {p["name"]: p for p in people}
    rows: list[Rec] = []
    for name in names:
        rec = by_name.get(name)
        if rec is None:
            rows.append({"name": name, "affiliation": unknown("not in contributor records")})
        else:
            rows.append(
                {
                    "name": name,
                    "person_id": rec["person_id"],
                    "affiliation": rec["affiliation"],
                    "kind": rec["kind"],
                }
            )
    return rows


people = json.loads(docs.read(id="people/contributors")["text"])["contributors"]
history = json.loads(docs.read(id="history/disclosures")["text"])["disclosures"]
priorities = json.loads(docs.read(id="venture/priorities")["text"])["priorities"]
note_ids = sorted(
    i["id"] for i in docs.list(query="engineering note")["items"] if i["id"].startswith("notes/")
)

saved: list[Rec] = []
for note_id in note_ids:
    text = docs.read(id=note_id)["text"]
    head = re.search(r"^#\s+(INV-\d+)\s+(.+?)\s+\(engineering note", text, re.MULTILINE)
    if head is None:
        continue
    inv = head.group(1)
    meta = re.search(r"Author:\s*(.+?)\.\s*Date:\s*(\S+?)\.\s*Note version:\s*(\d+)", text)
    names = [
        n.strip().rstrip(".") for n in (field(text, "Contributors") or "").split(",") if n.strip()
    ]
    values = {
        k: field(text, label)
        for k, label in (
            ("problem", "Problem"),
            ("mechanism", "Mechanism"),
            ("alternatives", "Alternatives tried"),
        )
    }
    record: Rec = {
        "invention_id": inv,
        "title": head.group(2),
        "source": note_id,
        "author": meta.group(1) if meta else unknown("no author line"),
        "note_date": meta.group(2) if meta else unknown("no date line"),
        "note_version": int(meta.group(3)) if meta else unknown("no version line"),
        "contributors": contributor_rows(names, people)
        if names
        else unknown("no contributors listed"),
        "business_priority": business_priority(inv),
        "disclosures": [d for d in history if d["invention_id"] == inv],
        "unknowns": [
            {"field": f, "reason": "the note says this is not written down"}
            for f in missing_fields(text)
        ],
    }
    for key, value in values.items():
        record[key] = value if value else unknown("the note has no " + key + " line")
    ref = artifacts.save(
        kind="invention-record-" + inv.lower(), content=json.dumps(record, sort_keys=True)
    )
    saved.append(
        {
            "invention_id": inv,
            "artifact_id": ref["artifact_id"],
            "version": ref["version"],
            "unknowns": len(record["unknowns"]),
        }
    )

finish(json.dumps({"records": saved}, sort_keys=True))
