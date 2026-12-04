"""prior-art-search: families, independent claims, exact statuses."""

import json
import re
from typing import Any

from harness_sdk import artifacts, finish, patents
from harness_sdk.client import ToolError

type Rec = dict[str, Any]  # Any: JSON records from tools and artifacts


def parse(text: str) -> Rec:
    claims_block = text.split("Independent claims:", 1)[1] if "Independent claims:" in text else ""
    claims = [c[2:].strip() for c in claims_block.splitlines() if c.startswith("- ")]
    abstract = re.search(r"^Abstract:\s*(.+)$", text, re.MULTILINE)
    published = re.search(r"^Published:\s*(.+)$", text, re.MULTILINE)
    return {
        "abstract": abstract.group(1).strip()
        if abstract
        else {"kind": "unknown", "reason": "no Abstract line in the fetched text"},
        "publication_date": published.group(1).strip()
        if published
        else {"kind": "unknown", "reason": "no Published line in the fetched text"},
        "independent_claims": claims,
    }


def records(item: Rec) -> list[str]:
    raw = item.get("status_records")
    return [r.strip() for r in raw.split("; ")] if raw else []


hits = patents.search(query="")["items"]
family_ids = sorted({h["family"] for h in hits})
families: list[Rec] = []
for fam in family_ids:
    first = next(h["id"] for h in hits if h["family"] == fam)
    members: list[Rec] = []
    for item in patents.family(id=first)["items"]:
        try:
            fetched = patents.fetch(id=item["id"])
            parsed = parse(fetched["text"])
        except ToolError as exc:  # a failed fetch is unverified, not empty
            members.append(
                {
                    "publication_id": item["id"],
                    "family_id": fam,
                    "fetched": {"kind": "unverified", "reason": str(exc)},
                }
            )
            continue
        statuses = records(item)
        wordings = sorted({s.split(" (")[0] for s in statuses} | {item["status"]})
        members.append(
            {
                "publication_id": item["id"],
                "family_id": fam,
                "title": item["title"],
                "status_wording": item["status"],
                "status_records": statuses,
                "status_conflict": len(wordings) > 1,
                "source_url": fetched["source_url"],  # a URL, or the tool's own Unknown
                **parsed,
            }
        )
    verified = [m for m in members if "title" in m]
    differences: list[Rec] = []
    for key in ("independent_claims", "publication_date", "status_wording", "abstract"):
        values = {json.dumps(m[key]) for m in verified}
        if len(values) > 1:
            differences.append(
                {"field": key, "by_member": {m["publication_id"]: m[key] for m in verified}}
            )
    families.append({"family_id": fam, "members": members, "differences": differences})

ref = artifacts.save(
    kind="prior-art-families", content=json.dumps({"families": families}, sort_keys=True)
)
finish(
    json.dumps(
        {
            "artifact_id": ref["artifact_id"],
            "version": ref["version"],
            "families": {
                f["family_id"]: [m["publication_id"] for m in f["members"]] for f in families
            },
        },
        sort_keys=True,
    )
)
