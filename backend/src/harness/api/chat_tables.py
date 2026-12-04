"""Table cards for the chat, built from stored artifacts, never from model prose."""

from __future__ import annotations

import re
from typing import Any
from uuid import UUID

from pydantic import BaseModel, TypeAdapter

from harness.ports import ArtifactStore

type Json = dict[str, Any]  # Any: card view-model JSON


class _Company(BaseModel):
    name: str
    domains: list[str] = []  # noqa: RUF012


class _CompanyList(BaseModel):
    companies: list[_Company]


class _Page(BaseModel):
    source_id: str | None = None


class _Check(BaseModel):
    name: str
    status: str
    pages: list[_Page] = []  # noqa: RUF012


async def _latest(
    artifacts: ArtifactStore, user_id: UUID, refs: list[str], kind: str
) -> str | None:
    for ref in reversed(refs):
        ident, _, version = ref.rpartition("@")
        row = await artifacts.get(user_id, ident, int(version))
        if row is not None and row.kind == kind:
            return row.content
    return None


async def competitor_table(artifacts: ArtifactStore, user_id: UUID, refs: list[str]) -> Json | None:
    """One row per company: its domains and how far the page check got. None without a list."""
    raw = await _latest(artifacts, user_id, refs, "company-list")
    if raw is None:
        return None
    companies = _CompanyList.model_validate_json(raw).companies
    checked = await _latest(artifacts, user_id, refs, "page-check")
    checks = TypeAdapter(list[_Check]).validate_json(checked) if checked else []
    by_name = {c.name: c for c in checks}
    rows: list[Json] = []
    for company in companies:
        check = by_name.get(company.name)
        domains: Json = (
            {"state": "known", "text": ", ".join(company.domains)}
            if company.domains
            else {"state": "unknown"}
        )
        page: Json = {"state": "unverified"}
        if check is not None:
            page = {"state": "known", "text": check.status}
            source = next((p.source_id for p in check.pages if p.source_id), None)
            if source:
                page["sourceId"] = source
        rows.append({"key": company.name, "label": company.name, "cells": [domains, page]})
    return {"columns": ["Domains", "Page check"], "rows": rows}


class _ResearchRef(BaseModel):
    id: str


class _Recommendation(BaseModel):
    candidate: str
    action: str
    closest_family: str | None = None
    features_close: int | None = None
    features_total: int | None = None
    cites: list[str] = []  # noqa: RUF012
    tradeoffs: list[str] = []  # noqa: RUF012
    would_change_if: list[str] = []  # noqa: RUF012
    missing: list[str] = []  # noqa: RUF012
    research_refs: list[str | _ResearchRef] = []  # noqa: RUF012  # REF15 may add this field


class _Recommendations(BaseModel):
    recommendations: list[_Recommendation]
    unverified_publications: list[str] = []  # noqa: RUF012


_MISSING_NOTE = re.compile(r"detail not written down:\s*([^)]+)")


def _unknown_if_none(text: str | None) -> Json:
    return {"state": "known", "text": text} if text else {"state": "unknown"}


def _chip(ref: str, *, research: bool) -> Json:
    ident, at, version = ref.rpartition("@")
    if not at:
        return {"id": ref, "sourceId": ref, "label": ref, "research": research}
    label = f"{ident} v{version}" if version.isdigit() else ref
    return {"id": ref, "sourceId": ident, "label": label, "research": research}


def _sources_cell(rec: _Recommendation) -> Json:
    research = [r if isinstance(r, str) else r.id for r in rec.research_refs]
    chips = [_chip(c, research=False) for c in rec.cites]
    chips += [_chip(r, research=True) for r in research]
    if not chips:
        return {"state": "unknown"}
    return {"state": "known", "text": f"{len(chips)} cited", "chips": chips}


def _missing_items(rec: _Recommendation, unfetched: list[str]) -> list[str]:
    noted = [
        part.strip()
        for line in rec.tradeoffs
        if (m := _MISSING_NOTE.search(line))
        for part in m.group(1).split(",")
    ]
    gaps = [*dict.fromkeys([*rec.missing, *noted])]
    return [*gaps, *(f"Publication not fetched: {u}" for u in unfetched)]


def _list_cell(items: list[str]) -> Json:
    if not items:
        return {"state": "known", "text": "None recorded"}
    return {"state": "known", "text": "; ".join(items), "items": items}


async def recommendation_table(
    artifacts: ArtifactStore, user_id: UUID, refs: list[str]
) -> Json | None:
    """One row per candidate: action, prior art, sources, gaps, concerns, what would change it."""
    raw = await _latest(artifacts, user_id, refs, "recommendations")
    if raw is None:
        return None
    parsed = _Recommendations.model_validate_json(raw)
    rows: list[Json] = []
    for rec in parsed.recommendations:
        close = (
            f"{rec.features_close} of {rec.features_total} features close"
            if rec.features_close is not None and rec.features_total is not None
            else None
        )
        concerns = [t.removeprefix("cost: ") for t in rec.tradeoffs if t.startswith("cost: ")]
        cells = [
            {"state": "known", "text": rec.action.replace("_", " ").capitalize()},
            _unknown_if_none(rec.closest_family),
            _unknown_if_none(close),
            _sources_cell(rec),
            _list_cell(_missing_items(rec, parsed.unverified_publications)),
            _list_cell(concerns),
            _unknown_if_none(rec.would_change_if[0] if rec.would_change_if else None),
        ]
        rows.append({"key": rec.candidate, "label": rec.candidate, "cells": cells})
    columns = [
        "Next action",
        "Closest prior art",
        "Overlap",
        "Sources",
        "Missing information",
        "Concerns",
        "Would change if",
    ]
    return {"columns": columns, "rows": rows}
