"""fill-disclosure-forms: selection record first, then both forms per selected candidate."""

import json
import re
from typing import Any

from harness_sdk import artifacts, docs, finish, forms, patents
from harness_sdk.client import ToolError

type Rec = dict[str, Any]  # Any: JSON records from tools and artifacts


def field(text: str, label: str) -> str | None:
    m = re.search(r"^" + label + r":\s*(.+)$", text, re.MULTILINE)
    return m.group(1).strip() if m else None


def unknown_names(line: str) -> list[str]:
    head = re.split(r"\s+(?:is|are)\s+not\b", line)[0]
    return [re.sub(r"^the\s+", "", p.strip()) for p in re.split(r"\s+and\s+(?=the\b)", head)]


params: Rec = globals().get("PARAMS") or {}  # set by the loop from the user's answer
selected = sorted({str(s) for s in params.get("selected", [])})
if "selected" not in params:
    finish(json.dumps({"status": "blocked", "reason": "missing input: PARAMS['selected']"}))
elif not selected:
    finish(json.dumps({"selected": [], "note": "no selection: nothing filled"}))
else:
    sel = (
        artifacts.save(kind="selection", content=json.dumps({"candidates": selected}))
        if params.get("save_selection", True)
        else None  # a recheck refills some forms and leaves the person's selection alone
    )
    people = json.loads(docs.read(id="people/contributors")["text"])["contributors"]
    history = json.loads(docs.read(id="history/disclosures")["text"])["disclosures"]
    pub_ids: list[str] = []
    unread: list[str] = []
    for item in patents.search(query="")["items"]:
        try:
            patents.fetch(id=item["id"])
            pub_ids.append(item["id"])
        except ToolError:
            unread.append(item["id"])  # not read, so not cited
    market = field(docs.read(id="venture/overview")["text"], "Market")
    market = (market or "").split(". Buyer")[0].rstrip(".")
    notes = {
        i["id"]: i["id"]
        for i in docs.list(query="engineering note")["items"]
        if i["id"].startswith("notes/")
    }
    filled: list[Rec] = []
    for note_id in sorted(notes):
        text = docs.read(id=note_id)["text"]
        head = re.search(r"^#\s+(INV-\d+)\s+(.+?)\s+\(engineering note", text, re.MULTILINE)
        if head is None or head.group(1) not in selected:
            continue
        inv, title = head.group(1), head.group(2)
        names = [n.strip().rstrip(".") for n in (field(text, "Contributors") or "").split(",")]
        names = [n for n in names if n]
        by_name = {p["name"]: p for p in people}
        who = [
            n + " (" + by_name[n]["affiliation"] + ", " + by_name[n]["kind"] + ")"
            if n in by_name
            else n + " (affiliation Unknown)"
            for n in names
        ]
        affiliations = sorted({by_name[n]["affiliation"] for n in names if n in by_name})
        disclosures = [d for d in history if d["invention_id"] == inv]
        public = sorted(d["date"] for d in disclosures if "public" in d["kind"])
        missing_line = field(text, "MISSING")
        missing = unknown_names(missing_line) if missing_line else []
        mech, problem, alt = (
            field(text, f) for f in ("Mechanism", "Problem", "Alternatives tried")
        )
        questions = ["Unknown: " + m for m in missing]
        disclosure_fields: dict[str, str] = {
            "title": title,
            "source_references": ", ".join([note_id, *pub_ids]),
            "figure_list": "No figures are listed in the engineering note",
            "prior_art_matrix": "see the feature-matrix and prior-art-families artifacts",
            "unresolved_questions": "; ".join(questions) if questions else "none recorded",
            "coverage_questions_for_counsel": (
                "Which aspects of " + title + " are worth protecting, given the cited references?"
            ),
            "public_disclosure_history": "; ".join(
                d["disclosure_id"] + " " + d["date"] + " " + d["kind"] for d in disclosures
            )
            or "none recorded",
        }
        if who:
            disclosure_fields["contributors"] = "; ".join(who)
        else:
            questions.append("Unknown: no contributors listed")
        if problem:
            disclosure_fields["problem"] = problem
        if alt:
            disclosure_fields["alternatives"] = alt
        if mech and not missing:
            disclosure_fields["technical_explanation"] = mech
        worksheet_fields: dict[str, str] = {
            "ownership_notes": (
                "contributors' affiliations: "
                + (", ".join(who) or "none recorded")
                + "; no assignment agreements are in the records"
            ),
            "jurisdictions_to_consider": "the venture's stated market: "
            + market
            + " (counsel to confirm; not a choice)",
            "earliest_public_disclosure": public[0] if public else "none recorded",
        }
        if affiliations:
            worksheet_fields["applicant_entity"] = ", ".join(affiliations)
        if names:
            worksheet_fields["inventors"] = ", ".join(names)
        if not market:
            del worksheet_fields["jurisdictions_to_consider"]
            questions.append("Unknown: the venture overview states no market")
        disclosure_fields["unresolved_questions"] = "; ".join(questions) or "none recorded"
        a = forms.fill(form="disclosure_form:" + inv, fields=disclosure_fields)
        b = forms.fill(form="filing_worksheet:" + inv, fields=worksheet_fields)
        filled.append({"candidate": inv, "form_ids": [a["form_id"], b["form_id"]]})
    result: Rec = {"selected": selected, "forms": filled, "unread_publications": unread}
    if sel is not None:
        result["selection"] = sel["artifact_id"] + "@" + str(sel["version"])
    finish(json.dumps(result, sort_keys=True))
