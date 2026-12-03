"""find-competitors: search leads only. A snippet is a pointer to a page, not a fact."""

import json

from harness_sdk import artifacts, finish, products

PRODUCT_TERMS = ("radar", "occupancy", "headcount", "presence", "pricing")
ALTERNATIVE_TERMS = ("badge", "manual", "wi-fi")


def search_leads() -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    """Competitor hits and manual-alternative hits (an alternative hit is never a competitor)."""
    alternatives: dict[str, dict[str, str]] = {}
    for term in ALTERNATIVE_TERMS:
        for hit in products.search(term)["items"]:
            alternatives.setdefault(hit["result_id"], hit)
    competitors: dict[str, dict[str, str]] = {}
    for term in PRODUCT_TERMS:
        for hit in products.search(term)["items"]:
            if hit["result_id"] not in alternatives:
                competitors.setdefault(hit["result_id"], hit)
    return (
        sorted(competitors.values(), key=lambda h: h["result_id"]),
        sorted(alternatives.values(), key=lambda h: h["result_id"]),
    )


def to_lead(hit: dict[str, str], kind: str) -> dict[str, str]:
    return {
        "result_id": hit["result_id"],
        "title": hit["title"],
        "url": hit["url"],
        "kind": kind,
        "search_hint": hit["snippet"],
        "evidence": "none",
    }


def main() -> None:
    competitors, alternatives = search_leads()
    leads = [to_lead(h, "competitor") for h in competitors]
    leads += [to_lead(h, "manual_alternative") for h in alternatives]
    ref = artifacts.save(kind="competitor-leads", content=json.dumps(leads, sort_keys=True))
    finish(json.dumps({"artifact": f"{ref['artifact_id']}@{ref['version']}", "leads": len(leads)}))


if __name__ == "__main__":
    main()
