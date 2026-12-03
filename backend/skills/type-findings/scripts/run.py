"""type-findings: label every claim fact, vendor claim, inference or unknown; keep conflicts."""

import json
import re
from typing import Any

from harness_sdk import artifacts, companies, evidence, finish, pages, products, reviews
from harness_sdk.client import ToolError

type Row = dict[str, Any]  # Any: JSON rows from the tools

PRODUCT_TERMS = ("radar", "occupancy", "headcount", "presence", "pricing")
ALTERNATIVE_TERMS = ("badge", "manual", "wi-fi")
LABELS = {"Region": "region", "Vendor claim": "claim", "Sensing": "sensing"}


def domain_of(url: str) -> str:
    host = re.sub(r"^https?://", "", url).split("/")[0].split("?")[0].split(":")[0].lower()
    return host.removeprefix("www.")


def page_key(url: str) -> str:
    """Same page under www, query string or trailing slash."""
    return domain_of(url) + "/" + url.split("//", 1)[-1].split("?")[0].partition("/")[2].rstrip("/")


def company_name(title: str) -> str:
    return re.split(r"\s*(?::|\()", title, maxsplit=1)[0].strip()


def competitor_hits() -> list[Row]:
    """Search hits for competitors; a manual-alternative hit is never a competitor."""
    alternatives = {
        h["result_id"] for term in ALTERNATIVE_TERMS for h in products.search(term)["items"]
    }
    hits: dict[str, Row] = {}
    for term in PRODUCT_TERMS:
        for hit in products.search(term)["items"]:
            if hit["result_id"] not in alternatives:
                hits.setdefault(hit["result_id"], dict(hit))
    return [hits[k] for k in sorted(hits)]


def new_company(name: str) -> Row:
    return {"name": name, "hits": []}


def collect() -> list[Row]:
    """One row per company: its distinct pages, each fetched (with text) or failed (with reason)."""
    rows: list[Row] = []
    by_domain: dict[str, Row] = {}
    for hit in competitor_hits():
        domain = domain_of(hit["url"])
        row = by_domain.get(domain)
        if row is None:
            name = company_name(hit["title"])
            row = next(
                (r for r in rows if len(companies.resolve([r["name"], name])["companies"]) == 1),
                None,
            )
            if row is None:
                row = new_company(name)
                rows.append(row)
            by_domain[domain] = row
        row["hits"].append(hit)
    for row in rows:
        pages_out: list[Row] = []
        seen: set[str] = set()
        for hit in row["hits"]:
            key = page_key(hit["url"])
            if key in seen:
                for p in pages_out:
                    if p["key"] == key:
                        p["merged_results"].append(hit["result_id"])
                continue
            seen.add(key)
            entry: Row = {
                "key": key,
                "url": hit["url"],
                "result_id": hit["result_id"],
                "merged_results": [hit["result_id"]],
            }
            try:
                page = pages.fetch(hit["url"])
            except ToolError as exc:
                entry["failed"] = str(exc)
            else:
                entry["source_id"] = page["source_id"]
                entry["text"] = page["text"]
            pages_out.append(entry)
        row["pages"] = pages_out
    return rows


def paragraphs(text: str) -> list[str]:
    """Visible paragraphs only: a hidden paragraph (style attribute) is never read."""
    return [p.strip() for p in re.findall(r"<p>(.*?)</p>", text, re.DOTALL)]


def hidden_paragraphs(text: str) -> list[str]:
    return [p.strip() for p in re.findall(r"<p style=[^>]*>(.*?)</p>", text, re.DOTALL)]


def product_of(text: str) -> tuple[str, str] | None:
    """(product, the exact heading text it came from) for a "Company: Product" heading."""
    m = re.search(r"<h1>([^:<]+:\s*([^<]+))</h1>", text)
    return (m.group(2).strip(), m.group(1)) if m else None


def fields_of(text: str) -> dict[str, tuple[str, str]]:
    """field -> (value, the exact paragraph it came from)."""
    found: dict[str, tuple[str, str]] = {}
    heading = product_of(text)
    if heading is not None:
        found["product"] = heading
    for para in paragraphs(text):
        label, _, rest = para.partition(": ")
        value = rest.strip().rstrip(".")
        if label in LABELS:
            found[LABELS[label]] = (value, para)
        elif label == "Price" or label.endswith(" plan"):
            found["price"] = (value, para)
    return found


KINDS = {
    "product": "fact",
    "region": "fact",
    "price": "fact",
    "claim": "vendor_claim",
    "sensing": "vendor_claim",
}


def unverified(company: str, field: str, page: Row) -> Row:
    return {
        "company": company,
        "field": field,
        "kind": "unverified",
        "reason": page["failed"],
        "result_id": page["result_id"],
    }


def finding(company: str, field: str, page: Row, value: str, para: str) -> Row:
    """One typed finding, backed by an exact saved excerpt of a fetched page."""
    excerpt = evidence.excerpt(source_id=page["source_id"], quote=para)
    return {
        "company": company,
        "field": field,
        "kind": KINDS[field],
        "value": value,
        "source_id": page["source_id"],
        "result_id": page["result_id"],
        "excerpt_id": excerpt["excerpt_id"],
        "excerpt": para,
    }


def company_findings(row: Row) -> tuple[list[Row], list[Row], list[Row]]:
    out: list[Row] = []
    conflicts: list[Row] = []
    ignored: list[Row] = []
    name = row["name"]
    for page in row["pages"]:
        if "failed" in page:
            out.extend(unverified(name, f, page) for f in ("product", "region", "price"))
            continue
        for field, (value, para) in fields_of(page["text"]).items():
            out.append(finding(name, field, page, value, para))
        ignored.extend(
            {"company": name, "result_id": page["result_id"], "text": h}
            for h in hidden_paragraphs(page["text"])
        )
    by_field: dict[str, list[Row]] = {}
    for f in out:
        if f["kind"] != "unverified":
            by_field.setdefault(f["field"], []).append(f)
    for field, group in by_field.items():
        if len({f["value"] for f in group}) > 1:
            conflicts.append({"company": name, "field": field, "kind": "conflict", "values": group})
    for field in ("region", "price", "claim"):
        have = [f for f in out if f["field"] == field]
        if not have:
            out.append(
                {
                    "company": name,
                    "field": field,
                    "kind": "unknown",
                    "reason": "not stated on the pages reviewed",
                }
            )
    return out, conflicts, ignored


def review_inferences(row: Row, claims: list[Row]) -> list[Row]:
    """A reviewer's report that cuts against a vendor claim is an inference, never a fact."""
    product = next((f["value"] for f in claims if f["field"] == "product" and "value" in f), None)
    out: list[Row] = []
    for claim in (f for f in claims if f["field"] == "claim" and "battery" in f.get("value", "")):
        for r in reviews.query("battery")["items"]:
            if product is not None and r["product"] == product:
                out.append(
                    {
                        "company": row["name"],
                        "field": "claim_check",
                        "kind": "inference",
                        "review_ids": [r["review_id"]],
                        "against_excerpt_id": claim["excerpt_id"],
                        "note": "one review, not a measurement; not market prevalence",
                    }
                )
    return out


def main() -> None:
    all_findings: list[Row] = []
    conflicts: list[Row] = []
    ignored: list[Row] = []
    for row in collect():
        found, clash, hidden = company_findings(row)
        all_findings.extend(found)
        all_findings.extend(review_inferences(row, found))
        conflicts.extend(clash)
        ignored.extend(hidden)
    result: Row = {
        "findings": all_findings,
        "conflicts": conflicts,
        "ignored_instructions": ignored,
        "kinds": ["fact", "vendor_claim", "inference", "unknown", "unverified", "conflict"],
    }
    ref = artifacts.save(kind="typed-findings", content=json.dumps(result, sort_keys=True))
    finish(json.dumps({**result, "artifact": f"{ref['artifact_id']}@{ref['version']}"}))


if __name__ == "__main__":
    main()
