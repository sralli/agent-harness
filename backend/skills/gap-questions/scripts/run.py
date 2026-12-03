"""gap-questions: questions for missing details. Never an answer."""

import json
import re
from typing import Any

from harness_sdk import artifacts, docs, finish

type Rec = dict[str, Any]  # Any: JSON records from tools and artifacts

REQUIRED = (
    ("Problem", "problem"),
    ("Mechanism", "mechanism"),
    ("Alternatives tried", "alternatives"),
    ("Contributors", "contributors"),
)


def field(text: str, label: str) -> str | None:
    m = re.search(r"^" + label + r":\s*(.+)$", text, re.MULTILINE)
    return m.group(1).strip() if m else None


def missing_names(line: str) -> list[str]:
    head = re.split(r"\s+(?:is|are)\s+not\b", line)[0]
    parts = re.split(r"\s+and\s+(?=the\b)", head)
    return [re.sub(r"^the\s+", "", p.strip()) for p in parts if p.strip()]


def question(inv: str, author: str | None, name_field: str, source_line: str) -> Rec:
    return {
        "candidate": inv,
        "field": name_field,
        "question": inv + ": what is the " + name_field + "?",
        "ask_of": author or {"kind": "unknown", "reason": "no Author line"},
        "source_line": source_line,
        "answer": {
            "kind": "unknown",
            "reason": "not yet answered by " + (author or "an unknown author"),
        },
    }


note_ids = sorted(
    i["id"] for i in docs.list(query="engineering note")["items"] if i["id"].startswith("notes/")
)
questions: list[Rec] = []
for note_id in note_ids:
    text = docs.read(id=note_id)["text"]
    head = re.search(r"^#\s+(INV-\d+)\s", text, re.MULTILINE)
    if head is None:
        continue
    inv = head.group(1)
    who = re.search(r"Author:\s*(.+?)\.\s*Date", text)
    author = who.group(1) if who else None
    line = field(text, "MISSING")
    if line:
        for name in missing_names(line):
            questions.append(question(inv, author, name, "MISSING: " + line))
    open_point = field(text, "Open point")
    if open_point and not open_point.lower().startswith("none"):
        questions.append(question(inv, author, "open point", "Open point: " + open_point))
    for label, key in REQUIRED:
        if field(text, label) is None:
            questions.append(question(inv, author, key, "no '" + label + "' line"))

ref = artifacts.save(
    kind="gap-questions", content=json.dumps({"questions": questions}, sort_keys=True)
)
finish(
    json.dumps(
        {
            "artifact_id": ref["artifact_id"],
            "version": ref["version"],
            "questions": [[q["candidate"], q["field"]] for q in questions],
        }
    )
)
