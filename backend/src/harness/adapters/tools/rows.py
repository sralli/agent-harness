"""Typed table rows: a value missing in the source is Unknown, never "", 0 or "None"."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from harness.domain.types import Unknown

type Cell = str | int | float | bool | Unknown


def to_cell(value: object) -> Cell:  # any JSON scalar from a fixture
    if value is None:
        return Unknown(reason="missing in the source")
    if isinstance(value, (str, int, float, bool)):
        return value
    raise ValueError(f"not a scalar fixture value: {type(value).__name__}")


class RowsOut(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[dict[str, Cell]]
