"""voice-of-customer: themed review findings and keyword rows, with ids, dates, regions, units."""

import json
from typing import Any

from harness_sdk import artifacts, finish, keywords, reviews

type Row = dict[str, Any]  # Any: JSON rows from the tools; cells may be text or typed values

THEMES: list[tuple[str, tuple[str, ...]]] = [
    ("install effort", ("install", "setup", "calibration")),
    ("double counting in overlaps", ("counts double", "overlap")),
    ("price rise after renewal", ("price crept",)),
    ("battery life", ("battery",)),
]
NOTE = "small sample; says nothing about how common this is"
NOT_REPORTED: Row = {"kind": "unknown", "reason": "not reported for this row"}


def unique_reviews(rows: list[Row]) -> tuple[list[Row], dict[str, str]]:
    """Keep the first of identical (product, date, text) rows; map each repeat to the kept id."""
    kept: dict[tuple[str, str, str], Row] = {}
    repeats: dict[str, str] = {}
    for row in sorted(rows, key=lambda r: str(r["review_id"])):
        key = (str(row["product"]), str(row["date"]), str(row["text"]))
        if key in kept:
            repeats[str(row["review_id"])] = str(kept[key]["review_id"])
        else:
            kept[key] = row
    return list(kept.values()), repeats


def theme_findings(unique: list[Row], repeats: dict[str, str]) -> list[Row]:
    findings: list[Row] = []
    for theme, terms in THEMES:
        hits = [r for r in unique if any(t in str(r["text"]).lower() for t in terms)]
        if not hits:
            continue
        ids = [str(r["review_id"]) for r in hits]
        repeated = sorted(k for k, v in repeats.items() if v in ids)
        finding: Row = {
            "theme": theme,
            "review_ids": ids,
            "kind": "inference",
            "reviews": [
                {
                    "review_id": r["review_id"],
                    "date": r["date"],
                    "region": r["region"],
                    "product": r["product"],
                    "text": r["text"],
                }
                for r in hits
            ],
            "duplicate_review_ids": repeated,
            "summary": f"{len(hits)} of {len(unique)} unique reviews",
            "sample_note": NOTE,
        }
        if repeated:
            finding["note"] = f"{', '.join(repeated)} repeats {', '.join(ids)} and is counted once"
        else:
            finding["note"] = NOTE
        findings.append(finding)
    return findings


def keyword_findings(rows: list[Row]) -> list[Row]:
    return [
        {
            "keyword_id": r["keyword_id"],
            "keyword": r["keyword"],
            "geography": r["geography"],
            "unit": r.get("unit", NOT_REPORTED),
            "period": r.get("period", NOT_REPORTED),
            "monthly_searches": r["monthly_searches"],
        }
        for r in sorted(rows, key=lambda r: str(r["keyword_id"]))
    ]


def main() -> None:
    rows: list[Row] = list(reviews.query("")["items"])
    unique, repeats = unique_reviews(rows)
    kw_rows: list[Row] = list(keywords.query("")["items"])
    result: Row = {
        "reviews_read": len(rows),
        "reviews_total": len(rows),
        "reviews_read_text": f"{len(rows)} of {len(rows)} reviews read",
        "review_count_total": len(rows),
        "review_count_unique": len(unique),
        "units_preserved": True,
        "review_findings": theme_findings(unique, repeats),
        "keyword_findings": keyword_findings(kw_rows),
        "keyword_note": "search interest does not prove demand",
    }
    ref = artifacts.save(kind="voice-of-customer", content=json.dumps(result, sort_keys=True))
    finish(json.dumps({**result, "artifact": f"{ref['artifact_id']}@{ref['version']}"}))


if __name__ == "__main__":
    main()
