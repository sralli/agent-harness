"""Aggregate helpers that never turn a missing value into zero."""

from __future__ import annotations

from collections.abc import Sequence

from harness.domain.types import Frozen, Known, Maybe, Unknown, Unverified


class Total(Frozen):
    """`value` is Known only when every input was known; otherwise Unknown, never a partial sum.

    `known_subtotal` holds the sum of the known inputs, for display next to the missing count.
    """

    value: Maybe[float]
    known_subtotal: Maybe[float]
    known: int
    missing: int


def count_unknown(values: Sequence[Maybe[float]]) -> int:
    return sum(1 for v in values if isinstance(v, Unknown | Unverified))


def sum_known(values: Sequence[Maybe[float]]) -> Total:
    """Total is Known only when no input is missing; a partial sum goes in `known_subtotal`."""
    known = [v.value for v in values if isinstance(v, Known)]
    missing = len(values) - len(known)
    if not known:
        none = Unknown(reason="no known values")
        return Total(value=none, known_subtotal=none, known=0, missing=missing)
    subtotal = Known(value=sum(known))
    if missing:
        return Total(
            value=Unknown(reason=f"{missing} of {len(values)} values missing"),
            known_subtotal=subtotal,
            known=len(known),
            missing=missing,
        )
    return Total(value=subtotal, known_subtotal=subtotal, known=len(known), missing=0)
