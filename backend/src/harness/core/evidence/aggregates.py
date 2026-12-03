"""Aggregate helpers that never turn a missing value into zero."""

from __future__ import annotations

from collections.abc import Sequence

from harness.domain.types import Frozen, Known, Maybe, Unknown, Unverified


class Total(Frozen):
    """A sum over known values. `value` is Unknown when no value was known, never 0."""

    value: Maybe[float]
    known: int
    missing: int


def count_unknown(values: Sequence[Maybe[float]]) -> int:
    return sum(1 for v in values if isinstance(v, Unknown | Unverified))


def sum_known(values: Sequence[Maybe[float]]) -> Total:
    """Sum the known values. The missing ones are counted, not added.

    With no known value the total is Unknown, so an empty or all-missing column cannot read as 0.
    """
    known = [v.value for v in values if isinstance(v, Known)]
    missing = len(values) - len(known)
    if not known:
        return Total(value=Unknown(reason="no known values"), known=0, missing=missing)
    return Total(value=Known(value=sum(known)), known=len(known), missing=missing)
