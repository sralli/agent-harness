"""Typed readers for the JSON facts a rule is given."""

from __future__ import annotations

from typing import Any, cast

type Row = dict[str, Any]  # Any: one JSON object from the facts


def rows(value: object) -> list[Row]:
    if not isinstance(value, list):
        return []
    return [cast(Row, v) for v in cast(list[object], value) if isinstance(v, dict)]


def strings(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(v) for v in cast(list[object], value)]


def row(value: object) -> Row:
    return cast(Row, value) if isinstance(value, dict) else {}
