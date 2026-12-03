"""Typed table rows. A value is a plain scalar, or typed as Known, Unknown or Unverified as the
fixtures write it. A missing value is never "", 0 or "None"."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from harness.domain.errors import ToolFailure
from harness.domain.types import Known, Unknown, Unverified

type Scalar = str | int | float | bool
type Cell = Scalar | Known[Scalar] | Unknown | Unverified


def to_cell(value: object) -> Cell:  # any JSON value from a fixture
    if isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, dict):
        kind = value.get("kind")  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
        reason = value.get("reason")  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
        inner = value.get("value")  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
        if kind == "known" and isinstance(inner, (str, int, float, bool)):
            return Known[Scalar](value=inner)
        if kind in ("unknown", "unverified") and isinstance(reason, str) and reason:
            return Unknown(reason=reason) if kind == "unknown" else Unverified(reason=reason)
    raise ToolFailure(f"fixture value is not a scalar or a typed value: {value!r}")


class RowsOut(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[dict[str, Cell]]


def cell_text(cell: Cell) -> str:
    """Searchable text of a cell: its value, or the reason it is missing."""
    if isinstance(cell, Known):
        return str(cell.value)  # pyright: ignore[reportUnknownArgumentType]
    if isinstance(cell, (Unknown, Unverified)):
        return cell.reason
    return str(cell)
