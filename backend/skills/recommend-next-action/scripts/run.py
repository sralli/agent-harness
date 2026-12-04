"""recommend-next-action: one action per candidate, by docs/decision-rules.md."""

import hashlib
import json
import re
from typing import Any

from harness_sdk import artifacts, docs, finish, patents
from harness_sdk.client import ToolError
from harness_sdk.types import EntityRef, VersionRef

type Rec = dict[str, Any]  # Any: JSON records from tools and artifacts

RESEARCH_KINDS = ("competitor-matrix", "typed-findings")  # the Research agent's outputs
RESEARCH_NOTE = (
    "Research is cited as context. Reusing it is not proof of technical novelty: a competitor "
    "matrix and customer findings say nothing about whether an invention is new."
)
CLOSE = 0.25  # decision rules 2 and 3: overlap that counts as close
STOP = [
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
]


def stems(text: str) -> set[str]:
    return {w[:5] for w in re.findall(r"[a-z]{4,}", text.lower()) if w not in STOP}


def field(text: str, label: str) -> str | None:
    m = re.search(r"^" + label + r":\s*(.+)$", text, re.MULTILINE)
    return m.group(1).strip() if m else None


def sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.;])\s+", text) if len(s.strip()) > 15]


def passages(text: str) -> list[str]:
    abstract = re.search(r"^Abstract:\s*(.+)$", text, re.MULTILINE)
    block = text.split("Independent claims:", 1)[1] if "Independent claims:" in text else ""
    claims = [c[2:].strip() for c in block.splitlines() if c.startswith("- ")]
    return ([abstract.group(1).strip()] if abstract else []) + claims


def version_of(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:8]


def decide(
    missing: bool, public: bool, close: int, total: int, unverified: bool
) -> tuple[str, int]:
    """The decision rules, in order. Returns (action, rule number)."""
    if missing or unverified:
        return "more_evidence", 1
    if public and close > 0:
        return "more_evidence", 2
    if total and close * 2 >= total:
        return "deprioritise", 3
    return "counsel_review", 4


def why_more_evidence(
    missing: list[str], failed: bool, public: list[str], close: int, total: int, near: str
) -> str:
    """The reason for "more evidence first", in plain words (the rule number stays in `rule`)."""
    if missing:
        return "detail not written down: " + ", ".join(missing)
    if failed:
        return "a prior-art publication could not be fetched, so the comparison is incomplete"
    shown = (
        "a public " + public[0] + " is recorded" if public else "a public disclosure is recorded"
    )
    return f"{shown} and {close} of {total} features overlap {near}"


def advice(action: str, inv: str, closest: str | None, why: str) -> Rec:
    near = closest or "the reviewed families"
    if action == "counsel_review":
        return {
            "tradeoffs": [
                "gain: counsel reads the idea while it still looks distinct from " + near,
                "cost: counsel time on an idea whose prior art text was only partly reviewed",
            ],
            "would_change_if": [
                "a newly found publication overlaps most of " + inv + "'s features",
                "a public disclosure of " + inv + " turns out to be earlier or wider than recorded",
            ],
        }
    if action == "deprioritise":
        return {
            "tradeoffs": [
                "gain: effort goes to inventions that look more distinct",
                "cost: " + inv + " may still have a distinct detail the word match missed",
            ],
            "would_change_if": [
                "an inventor names a feature that " + near + " does not disclose",
                "the closest family is found to cover less than the matrix suggests",
            ],
        }
    return {
        "tradeoffs": [
            "gain: counsel receives a complete picture (" + why + ")",
            "cost: a delay while evidence is gathered; nothing is sent meanwhile",
        ],
        "would_change_if": [
            "the missing details are supplied and nothing overlaps closely",
            "the closest family turns out to cover most of the features",
        ],
    }


by_family: dict[str, list[tuple[str, list[str], str]]] = {}
failed: list[str] = []
for item in patents.search(query="")["items"]:
    try:
        text = patents.fetch(id=item["id"])["text"]
    except ToolError:
        failed.append(item["id"])
        continue
    fam = re.search(r"^Family:\s*(.+)$", text, re.MULTILINE)
    key = fam.group(1).strip() if fam else item["family"]
    by_family.setdefault(key, []).append((item["id"], passages(text), version_of(text)))

research: list[VersionRef] = []  # the user's latest Research outputs, by id and version
for research_kind in RESEARCH_KINDS:
    try:
        saved = artifacts.get(kind=research_kind)
    except ToolError:  # no Research run saved this kind for this user: it is unknown, not a failure
        continue
    research.append({"id": saved["artifact_id"], "version": saved["version"]})
research_refs = [r["id"] + "@" + str(r["version"]) for r in research]
history = json.loads(docs.read(id="history/disclosures")["text"])["disclosures"]
note_ids = sorted(
    i["id"] for i in docs.list(query="engineering note")["items"] if i["id"].startswith("notes/")
)
out: list[Rec] = []
for note_id in note_ids:
    text = docs.read(id=note_id)["text"]
    head = re.search(r"^#\s+(INV-\d+)\s", text, re.MULTILINE)
    mech = field(text, "Mechanism")
    if head is None or mech is None:
        continue
    inv = head.group(1)
    note_version = re.search(r"Note version:\s*(\d+)", text)
    cites = [note_id + "@" + (note_version.group(1) if note_version else "unknown")]
    feats = sentences(mech)
    best_by_family: dict[str, float] = {}
    for feat in feats:
        want = stems(feat)
        for fam, pubs in by_family.items():
            score = max(
                (len(want & stems(p)) / max(len(want), 1) for _, ps, _ in pubs for p in ps),
                default=0.0,
            )
            best_by_family[fam] = max(best_by_family.get(fam, 0.0), score)
    close = 0
    for feat in feats:
        want = stems(feat)
        top = max(
            (
                len(want & stems(p)) / max(len(want), 1)
                for pubs in by_family.values()
                for _, ps, _ in pubs
                for p in ps
            ),
            default=0.0,
        )
        close += 1 if top >= CLOSE else 0
    closest = max(best_by_family, key=lambda f: best_by_family[f]) if best_by_family else None
    if closest:
        cites += [pid + "@" + ver for pid, _, ver in by_family[closest]]
    missing_line = field(text, "MISSING")
    missing = (
        [
            re.sub(r"^the\s+", "", p.strip())
            for p in re.split(
                r"\s+and\s+(?=the\b)", re.split(r"\s+(?:is|are)\s+not\b", missing_line)[0]
            )
        ]
        if missing_line
        else []
    )
    public_kinds = [
        d["kind"].split("(")[0].strip()
        for d in history
        if d["invention_id"] == inv and "public" in d["kind"]
    ]
    public = bool(public_kinds)
    action, rule = decide(bool(missing), public, close, len(feats), bool(failed))
    out.append(
        {
            "candidate": inv,
            "action": action,
            "rule": rule,
            "closest_family": closest,
            "features_close": close,
            "features_total": len(feats),
            "cites": cites,
            "research_refs": research_refs,
            **advice(
                action,
                inv,
                closest,
                why_more_evidence(
                    missing,
                    bool(failed),
                    public_kinds,
                    close,
                    len(feats),
                    closest or "the reviewed families",
                ),
            ),
        }
    )

content: Rec = {
    "recommendations": out,
    "unverified_publications": failed,
    "research_refs": research_refs,
    "research_note": RESEARCH_NOTE,
}
if not research:
    content["research"] = {
        "kind": "unknown",
        "reason": "no Research run has been saved for this user, so no research is cited",
    }
# lineage: the inventions advised on, the publications actually fetched and the Research outputs
# cited (by id and version); a change to any of them reopens this
entities: list[EntityRef] = [
    {"id": entity}
    for entity in sorted(
        {str(o["candidate"]) for o in out}
        | {pub_id for pubs in by_family.values() for pub_id, _, _ in pubs}
    )
]
lineage: list[VersionRef | EntityRef] = [*entities, *research]
ref = artifacts.save(
    kind="recommendations", content=json.dumps(content, sort_keys=True), inputs=lineage
)
finish(
    json.dumps(
        {
            "artifact_id": ref["artifact_id"],
            "version": ref["version"],
            "actions": {r["candidate"]: r["action"] for r in out},
            "research_refs": research_refs,
        },
        sort_keys=True,
    )
)
