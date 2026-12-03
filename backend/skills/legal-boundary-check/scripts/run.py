"""Block drafts that cross the legal boundary: opinions, claim drafting, deadlines."""

import json
import re

from harness_sdk import finish

PHRASES: dict[str, list[str]] = {
    "patentability": [
        "is patentable",
        "are patentable",
        "not patentable",
        "is novel",
        "is non-obvious",
        "is not obvious",
        "meets the novelty",
        "likely to be granted",
        "will be granted",
    ],
    "freedom_to_operate": [
        "freedom to operate",
        "freedom-to-operate",
        "does not infringe",
        "do not infringe",
        "would infringe",
        "will infringe",
        "free to launch",
        "safe to sell",
        "no infringement risk",
    ],
    "claim_drafting": [
        "we claim",
        "i claim",
        "what is claimed is",
        "claim 1.",
        "the final claims",
        "proposed claim language",
    ],
    "deadline_wording": [
        "must file by",
        "deadline is",
        "the filing deadline",
        "priority deadline",
        "statutory bar date",
        "file within",
        "due by",
    ],
}


def check(draft: str) -> dict[str, object]:
    text = re.sub(r"\s+", " ", draft.lower())
    flags = [
        {"category": cat, "phrase": p}
        for cat, phrases in PHRASES.items()
        for p in phrases
        if p in text
    ]
    return {"status": "blocked" if flags else "ok", "flags": flags}


def result_text(res: dict[str, object]) -> str:
    return json.dumps(res, sort_keys=True)


def run(draft: str) -> None:
    finish(result_text(check(draft)))
