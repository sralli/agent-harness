"""What a model-written code run read, so its saves carry lineage whether or not the code did.

The door sees every call, so it records the artifacts and documents a code run read and hands
them to each save in that run as `StepContext.lineage`. The run is the step plus the code hash,
so a rewritten attempt starts clean. A script's own `inputs=` is never replaced: the saved
lineage is the code's explicit inputs first, then these.
"""

from __future__ import annotations

import json
import re
from typing import Any, cast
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
_ANY_INVENTION = re.compile(r"\bINV-\d+\b", re.IGNORECASE)


def invention_of(text: str) -> str | None:
    """The one invention a name or a save is about (`invention-record-inv-2`, `form:INV-4`)."""
    found = {m.upper() for m in _ANY_INVENTION.findall(text)}
    return found.pop() if len(found) == 1 else None


def save_subject(args: dict[str, Any]) -> str | None:
    """The invention a save is about, from what it names: kind, form, candidate, content."""
    content: object = args.get("content")
    if isinstance(content, str):  # the SDK sends content as JSON text
        try:
            content = json.loads(content)
        except ValueError:
            content = None
    named = [str(args.get(k, "")) for k in ("kind", "form", "candidate")]
    if isinstance(content, dict):
        body = cast(dict[str, object], content)
        named += [str(body.get(k, "")) for k in ("candidate", "invention_id")]
    return invention_of(" ".join(named))


class RunLineage:
    def __init__(self, log: ToolCallLog) -> None:
        self._log = log
        self._reads: dict[RunKey, dict[Ref, str | None]] = {}  # each read and its invention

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
            reads[ref] = invention_of(named)

    async def for_save(self, ctx: StepContext, args: dict[str, Any]) -> tuple[Ref, ...]:
        """The run's reads plus the artifacts earlier steps of this run saved (the step's
        declared inputs), for the save about to run. A save about one invention leaves out
        what belongs to another, so a change to INV-1 never makes INV-4's work stale."""
        key = self._key(ctx)
        if key is None:
            return ()
        subject = save_subject(args)
        tags: dict[Ref, str | None] = {}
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
                tags[ref] = invention_of(f"{row.args_summary} {row.result.get('kind', '')}")
        tags.update(self._reads.get(key, {}))
        refs = [*earlier.values(), *self._reads.get(key, {})]
        if subject is not None:
            refs = [r for r in refs if tags.get(r) in (None, subject)]
        return tuple(dict.fromkeys(refs))
