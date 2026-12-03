"""scope-research: segment, geography and boundary, with questions only for what is missing."""

import json
import re

from harness_sdk import artifacts, docs, finish

QUESTIONS = {
    "segment": "Which customer segment is this research for?",
    "geography": "Which countries or regions are in scope?",
    "boundary": "What problem defines the research boundary (what counts as a competitor)?",
}


def _line(text: str, label: str) -> str | None:
    found = re.search(rf"^{label}:\s*(.+)$", text, flags=re.MULTILINE)
    return found.group(1).strip() if found else None


def _known(value: str) -> dict[str, object]:
    return {"state": "known", "value": value}


def build_scope(overview: str) -> dict[str, object]:
    market = _line(overview, "Market")
    segment = geography = None
    if market:
        parts = re.match(r"(.+?)\s+in the\s+([^.]+)", market)
        if parts:
            segment = parts.group(1).strip()
            geography = re.sub(r"\bthe\s+", "", parts.group(2)).replace(" and ", ", ")
    boundary = _line(overview, "Problem")
    values = {"segment": segment, "geography": geography, "boundary": boundary}
    scope: dict[str, object] = {
        name: _known(v) if v else {"state": "unknown"} for name, v in values.items()
    }
    scope["questions"] = [QUESTIONS[name] for name, v in values.items() if not v]
    return scope


def main() -> None:
    scope = build_scope(docs.read("venture/overview")["text"])
    ref = artifacts.save(kind="research-scope", content=json.dumps(scope, sort_keys=True))
    finish(json.dumps({"artifact": f"{ref['artifact_id']}@{ref['version']}", **scope}))


if __name__ == "__main__":
    main()
