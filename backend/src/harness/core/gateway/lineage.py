"""What a model-written code run read, so its saves carry lineage whether or not the code did.

The door sees every call, so it records the artifacts and documents a code run read and hands
them to each save in that run as `StepContext.lineage`. The run is the step plus the code hash,
so a rewritten attempt starts clean. A script's own `inputs=` is never replaced: the saved
lineage is the code's explicit inputs first, then these.
"""

from __future__ import annotations

import re
from typing import Any
from uuid import UUID

from harness.domain.context import StepContext
from harness.domain.results import ToolResult
from harness.domain.types import EntityRef, ToolOutcome, VersionRef
from harness.ports import ToolCallLog

type Ref = VersionRef | EntityRef
type RunKey = tuple[UUID, str, str, str]

SAVES = frozenset({"artifacts.save", "forms.fill", "packets.build"})
_ENTITY_READS = frozenset({"docs.read", "patents.fetch"})  # the id read is the lineage entity
_INVENTION = re.compile(r"(?:^|/)(INV-\d+)(?=$|[-_.])|^invention-record-(INV-\d+)$")


class RunLineage:
    def __init__(self, log: ToolCallLog) -> None:
        self._log = log
        self._reads: dict[RunKey, dict[Ref, None]] = {}

    @staticmethod
    def _key(ctx: StepContext) -> RunKey | None:
        if not ctx.auto_lineage or ctx.call_site is None:
            return None
        return (ctx.user_id, ctx.run_id, ctx.step_id, ctx.call_site.code_hash)

    def note(self, ctx: StepContext, args: dict[str, Any], result: ToolResult) -> None:
        """Remember a read that answered (this call or an earlier one with the same answer)."""
        key = self._key(ctx)
        if key is None or result.outcome is not ToolOutcome.OK:
            return
        refs: list[Ref] = []
        named = ""
        if result.tool == "artifacts.get":
            data = result.data
            refs.append(VersionRef(id=str(data["artifact_id"]), version=int(data["version"])))
            named = str(data["kind"])
        elif result.tool in _ENTITY_READS:
            refs.append(EntityRef(id=str(args["id"])))
            named = str(args["id"])
        found = _INVENTION.search(named)  # an invention's notes or record: the invention itself
        if found:
            refs.append(EntityRef(id=found.group(1) or found.group(2)))
        reads = self._reads.setdefault(key, {})
        for ref in refs:
            reads[ref] = None

    async def for_save(self, ctx: StepContext) -> tuple[Ref, ...]:
        """The run's reads plus the artifacts earlier steps of this run saved (the step's
        declared inputs), for the save about to run."""
        key = self._key(ctx)
        if key is None:
            return ()
        earlier: dict[str, Ref] = {}
        for row in await self._log.list_for_run(ctx.user_id, ctx.run_id):
            if (
                row.tool == "artifacts.save"
                and row.outcome is ToolOutcome.OK
                and row.step_id != ctx.step_id
            ):
                ref = VersionRef(
                    id=str(row.result["artifact_id"]), version=int(row.result["version"])
                )
                earlier[ref.id] = ref
        return tuple(dict.fromkeys([*earlier.values(), *self._reads.get(key, {})]))
