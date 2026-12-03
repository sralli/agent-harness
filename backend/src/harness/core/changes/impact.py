"""Which inputs a collection change touches."""

from __future__ import annotations

from typing import Protocol

from harness.core.changes.models import CollectionDelta, ImpactedInput


class ImpactResolver(Protocol):
    def impacts(self, delta: CollectionDelta) -> list[ImpactedInput]:
        """The inputs touched by `delta`; empty when nothing depends on the change."""
        ...


class MemberImpacts:
    """Resolves from a table: member id -> the impacts it causes when added or changed.

    The table is built by the caller from the fixture (for example a publication's
    `relates_to`, or a contributor's `inventions`), so this class knows no fixture format.
    """

    def __init__(self, table: dict[str, list[ImpactedInput]]) -> None:
        self._table = table

    def impacts(self, delta: CollectionDelta) -> list[ImpactedInput]:
        out: dict[tuple[str, str], ImpactedInput] = {}
        for change in delta.changes:
            for impact in self._table.get(change.member_id, []):
                out[(impact.input_id, impact.reason)] = impact
        return list(out.values())
