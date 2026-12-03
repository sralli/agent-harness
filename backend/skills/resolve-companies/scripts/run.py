"""resolve-companies: one row per company. Domain first, then name."""

import json
import re
from collections.abc import Callable
from typing import TypedDict

from harness_sdk import artifacts, companies, finish, products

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


def domain_of(url: str) -> str:
    host = re.sub(r"^https?://", "", url).split("/")[0].split("?")[0].split(":")[0].lower()
    return host.removeprefix("www.")


def company_name(title: str) -> str:
    """The company part of a result title, before the colon or bracket."""
    return re.split(r"\s*(?::|\()", title, maxsplit=1)[0].strip()


class Company(TypedDict):
    name: str
    domains: list[str]
    urls: list[str]
    result_ids: list[str]


def group_by_domain(hits: list[dict[str, str]]) -> list[Company]:
    rows: dict[str, Company] = {}
    for hit in hits:
        domain = domain_of(hit["url"])
        row = rows.setdefault(
            domain,
            {"name": company_name(hit["title"]), "domains": [], "urls": [], "result_ids": []},
        )
        if domain not in row["domains"]:
            row["domains"].append(domain)
        if hit["url"] not in row["urls"]:
            row["urls"].append(hit["url"])
        row["result_ids"].append(hit["result_id"])
    return list(rows.values())


def merge_by_name(rows: list[Company], resolve: Callable[[list[str]], list[str]]) -> list[Company]:
    """Fold rows whose names the resolver treats as the same company into the earlier row."""
    merged: list[Company] = []
    for row in rows:
        target = next((m for m in merged if len(resolve([m["name"], row["name"]])) == 1), None)
        if target is None:
            merged.append(row)
            continue
        for key in ("domains", "urls", "result_ids"):
            target[key].extend(v for v in row[key] if v not in target[key])
    return merged


def main() -> None:
    hits, alternative_hits = search_leads()
    rows = merge_by_name(group_by_domain(hits), lambda n: companies.resolve(n)["companies"])
    alternatives = [
        {"name": h["title"], "url": h["url"], "result_ids": [h["result_id"]]}
        for h in alternative_hits
    ]
    listing = {"companies": rows, "manual_alternatives": alternatives}
    ref = artifacts.save(kind="company-list", content=json.dumps(listing, sort_keys=True))
    finish(
        json.dumps(
            {
                "artifact": f"{ref['artifact_id']}@{ref['version']}",
                "companies": len(rows),
                "from_results": len(hits),
            }
        )
    )


if __name__ == "__main__":
    main()
