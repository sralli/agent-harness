"""Table cards for the chat, built from stored artifacts, never from model prose."""

from __future__ import annotations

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
