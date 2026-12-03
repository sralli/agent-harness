"""check-pages: fetch product and pricing pages; a failed fetch is unverified, never a fact."""

import json
import re
from collections.abc import Callable
from typing import TypedDict

from harness_sdk import artifacts, companies, finish, pages, products
from harness_sdk.client import ToolError
from harness_sdk.pages import PagesFetchResult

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


def page_key(url: str) -> str:
    """Same page under www, query string or trailing slash."""
    return domain_of(url) + "/" + url.split("//", 1)[-1].split("?")[0].partition("/")[2].rstrip("/")


def check_company(row: Company, fetch: Callable[[str], PagesFetchResult]) -> dict[str, object]:
    checked: list[dict[str, str]] = []
    seen: set[str] = set()
    for url in row["urls"]:
        if page_key(url) in seen:
            continue
        seen.add(page_key(url))
        try:
            page = fetch(url)
        except ToolError as exc:
            checked.append({"url": url, "status": "unverified", "reason": str(exc)})
        else:
            checked.append(
                {
                    "url": url,
                    "status": "verified",
                    "source_id": page["source_id"],
                    "content_hash": page["content_hash"],
                }
            )
    failed = [p["url"] for p in checked if p["status"] == "unverified"]
    return {
        "name": row["name"],
        "status": "unverified" if failed else "verified",
        "failed_urls": failed,
        "pages": checked,
    }


def main() -> None:
    hits, _ = search_leads()
    rows = merge_by_name(group_by_domain(hits), lambda n: companies.resolve(n)["companies"])
    results = [check_company(r, lambda u: pages.fetch(u)) for r in rows]
    ref = artifacts.save(kind="page-check", content=json.dumps(results, sort_keys=True))
    unverified = [
        {"name": r["name"], "failed_urls": r["failed_urls"]}
        for r in results
        if r["status"] == "unverified"
    ]
    finish(
        json.dumps({"artifact": f"{ref['artifact_id']}@{ref['version']}", "unverified": unverified})
    )


if __name__ == "__main__":
    main()
