"""The Patent steps only a person starts: selection, then forms, field checks, packets, approvals.

The parent loop ends the run `blocked` at the `select` gate. This service takes the person's
choice, runs the later skills through the loop's own `CodeStep`, records each as a step, and asks
for one approval per ready packet. Its state is in the stores: whether a selection is still open
is read from the step rows.
"""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from dataclasses import replace
from typing import Any
from uuid import UUID

from harness.api.agui.seams import PendingInterrupt
from harness.api.chat_cards import selection_card
from harness.api.handoff_records import HandoffRecords
from harness.core.approvals import ApprovalService
from harness.core.loop import LoopDeps
from harness.core.loop.state import LoopState
from harness.core.loop.steps import step_runner
from harness.domain.context import StepContext
from harness.domain.errors import CodeRunFailed, NotFound
from harness.domain.loop import AgentManifest
from harness.domain.records import StepRecord
from harness.domain.types import (
    ArtifactStatus,
    CodeSource,
    CodeWriter,
    ExecutionMode,
    StepStatus,
    VersionRef,
)
from harness.ports import ArtifactStore, RunStore, StepStore

type Json = dict[str, Any]  # Any: skill results and params are JSON

AGENT = "patent"
SELECT_GATE = "select_gate"  # the gate function in agents/patent/phases.py
RECIPIENT = "counsel"
SELECTION_STEP = "handoff-selection"
PACKET_STEP = "packet"
FINISHED = frozenset({StepStatus.DONE, StepStatus.STALE, StepStatus.BLOCKED})


class Handoff:
    """What `select` produced: packets to ask about, and notes about the drafts left out."""

    def __init__(
        self,
        approval_ids: list[str],
        notes: list[str],
        asked: list[str],
        built: list[str] | None = None,
    ) -> None:
        self.approval_ids = approval_ids
        self.notes = notes
        self.asked = asked  # the candidates a send was requested for
        self.built = built  # the candidates whose packet exists; None: not a build


class Built:
    """What `build` made: the ready-to-ask packets and notes about candidates it could not
    prepare."""

    def __init__(self, packets: list[Json], notes: list[str]) -> None:
        self.packets = packets  # `{candidate, packet_id, version, readiness}` as saved
        self.notes = notes

    @property
    def built(self) -> list[str]:
        return sorted(str(p["candidate"]) for p in self.packets)


class PatentHandoff:
    def __init__(
        self,
        deps: LoopDeps,
        manifest: AgentManifest,
        approvals: ApprovalService,
        artifacts: ArtifactStore,
        steps: StepStore,
        runs: RunStore,
    ) -> None:
        self._deps = deps
        self._code = step_runner(deps, manifest)
        # the tested scripts, run when the model's code saved nothing usable (code mode only)
        self._script = step_runner(replace(deps, code_writer=CodeWriter.SCRIPT), manifest)
        self._records = HandoffRecords(artifacts)
        self._approvals = approvals
        self._artifacts = artifacts
        self._steps = steps
        self._runs = runs

    async def candidates(self, user_id: UUID, run_id: str) -> list[str]:
        """Invention ids read from the invention records this run saved."""
        found: list[str] = []
        for step in await self._steps.list_for_run(user_id, run_id):
            for ref in step.outputs:
                row = await self._artifacts.get(user_id, ref.id, ref.version)
                if row is not None and row.kind.startswith("invention-record-"):
                    found.append(str(json.loads(row.content)["invention_id"]))
        return sorted(dict.fromkeys(found))

    async def pending_selection(self, user_id: UUID, thread_id: str) -> PendingInterrupt | None:
        """The newest Patent run on the thread that stopped at select and was not yet answered."""
        runs = sorted(
            await self._runs.list_for_thread(user_id, thread_id), key=lambda r: r.created_at
        )
        for run in reversed(runs):
            steps = await self._steps.list_for_run(user_id, run.run_id)
            if any(
                s.step_id == f"{run.run_id}-{PACKET_STEP}" and s.status in FINISHED for s in steps
            ):
                # the handoff finished (a later change may have marked it stale or blocked, but
                # the packets exist); a failed or partial one shows the card again
                return None
            blocked = any(
                s.agent == AGENT and s.phase == "select" and s.status is StepStatus.BLOCKED
                for s in steps
            )
            if blocked:
                found = await self.candidates(user_id, run.run_id)
                return selection_card(run.run_id, found) if found else None
        return None

    async def select(
        self, user_id: UUID, thread_id: str, run_id: str, chosen: list[str]
    ) -> Handoff:
        await self.record_selection(user_id, thread_id, run_id, chosen)
        return await self.prepare(user_id, thread_id, run_id, chosen, chosen)

    async def record_selection(
        self, user_id: UUID, thread_id: str, run_id: str, chosen: list[str]
    ) -> None:
        """Save the person's choice as the `selection` artifact (the first half of `select`)."""
        allowed = await self.candidates(user_id, run_id)
        if not chosen or any(c not in allowed for c in chosen):
            raise NotFound(f"candidates {chosen} are not among {allowed}")
        await self._step(
            user_id, thread_id, run_id, "select", SELECTION_STEP, None, {"selected": chosen},
            code=_SAVE_SELECTION,
        )  # fmt: skip

    async def save_gap_answer(
        self, user_id: UUID, thread_id: str, run_id: str, answer: Json
    ) -> None:
        """Save what the person said to one gap question, next to the answers saved before."""
        step = f"gap-answer-{answer['candidate']}-{answer['field']}".replace(" ", "-")
        await self._step(
            user_id, thread_id, run_id, "select", step, None, answer, code=_SAVE_GAP_ANSWER
        )

    async def prepare(
        self,
        user_id: UUID,
        thread_id: str,
        run_id: str,
        chosen: list[str],
        ask_for: list[str],
        prefix: str = "",
        other_forms: dict[str, list[str]] | None = None,
        save_selection: bool = True,
    ) -> Handoff:
        """Forms, field checks and packets for `chosen` (`build`), then one approval request
        for each ready packet of `ask_for`. A recheck calls this with a `prefix` so its steps
        are its own, with `other_forms` (forms kept as they are) so the field checks still cover
        them, and with `save_selection` off so the person's own selection is left as it is."""
        built = await self.build(
            user_id, thread_id, run_id, chosen, prefix, other_forms, save_selection
        )
        asked = await self.ask(user_id, thread_id, run_id, prefix, built.packets, ask_for)
        return Handoff(asked.approval_ids, [*built.notes, *asked.notes], asked.asked, built.built)

    async def build(
        self,
        user_id: UUID,
        thread_id: str,
        run_id: str,
        chosen: list[str],
        prefix: str = "",
        other_forms: dict[str, list[str]] | None = None,
        save_selection: bool = True,
    ) -> Built:
        """The fill, field-check and packet steps. What each saved is read from the saved
        artifacts, by kind and candidate. A candidate whose step saved nothing usable gets the
        tested script as a fallback step, and one still missing is named in `notes`; nothing
        here raises for a bad step."""
        fill = {"selected": chosen, "save_selection": save_selection}
        who = (user_id, thread_id, run_id)
        forms, notes = await self._skill(
            *who, "prepare", prefix + "fill", "fill-disclosure-forms", chosen, fill,
            lambda _: self._records.forms(user_id, chosen),
        )  # fmt: skip
        have = [c for c in chosen if c in forms]
        if have:
            await self._list_forms(user_id, run_id, prefix + "fill", forms)
            _, said = await self._skill(
                *who, "prepare", prefix + "validate", "validate-fields", have,
                {"forms": {**(other_forms or {}), **forms}},
                lambda r: self._validated(user_id, r, have),
            )  # fmt: skip
            notes += said
        packets, said = await self._skill(
            *who, "packet", prefix + PACKET_STEP, "build-counsel-packet", have,
            {"selected": have}, lambda r: self._packets_of(user_id, r),
        )  # fmt: skip
        return Built(list(packets.values()), [*notes, *said])

    async def request(
        self,
        user_id: UUID,
        thread_id: str,
        run_id: str,
        name: str,
        packets: list[Json],
        recipient: str = RECIPIENT,
    ) -> list[Json]:
        """The `request-handoff` skill as a step: the tool door raises an approval for each
        ready packet. Returns the saved `handoff-request` rows (candidate, packet, status)."""
        params = {"packets": packets, "recipient": recipient}
        record = await self._run(
            user_id, thread_id, run_id, "handoff", name, "request-handoff", params
        )
        return await self._records.requests(user_id, record.outputs)

    async def _validated(
        self, user_id: UUID, record: StepRecord, who: list[str]
    ) -> dict[str, bool]:
        """The candidates the step's saved `field-validation` covers."""
        for ref in reversed(record.outputs):
            row = await self._artifacts.get(user_id, ref.id, ref.version)
            if row is not None and row.kind == "field-validation":
                body = json.loads(row.content)
                return {c: True for c in who if isinstance(body, dict) and c in body}
        return {}

    async def _packets_of(self, user_id: UUID, record: StepRecord) -> dict[str, Json]:
        packets = await self._records.packets(user_id, record.outputs)
        return {p["candidate"]: p for p in packets}

    async def _skill[T](
        self,
        user_id: UUID,
        thread_id: str,
        run_id: str,
        phase: str,
        name: str,
        skill: str,
        who: list[str],
        params: Json,
        read: Callable[[StepRecord], Awaitable[dict[str, T]]],
    ) -> tuple[dict[str, T], list[str]]:
        """One skill step for `who`, then what it saved by candidate. When the model's code
        saved nothing usable for someone, the tested script runs as a fallback step; whoever
        is still missing after that is named in a note. Never raises for a bad run."""
        record = await self._run(user_id, thread_id, run_id, phase, name, skill, params)
        found = await read(record) if record.status is StepStatus.DONE else {}
        if all(c in found for c in who):
            return found, []
        reason = record.fallback_reason or record.blocker or "nothing usable was saved"
        ran = ""
        if self._deps.mode is ExecutionMode.CODE and record.code_source is CodeSource.MODEL:
            ran = "; the tested script ran as a fallback"
            record = await self._run(
                user_id, thread_id, run_id, phase, f"{name}-fallback", skill, params,
                fallback=reason,
            )  # fmt: skip
            found = await read(record) if record.status is StepStatus.DONE else {}
        return found, [f"Preparing {c} failed: {reason}{ran}" for c in who if c not in found]

    async def ask(
        self,
        user_id: UUID,
        thread_id: str,
        run_id: str,
        prefix: str,
        packets: list[Json],
        ask_for: list[str],
    ) -> Handoff:
        """One approval request for each ready, current packet of `ask_for`; notes for the rest.
        `packets` are `{candidate, packet_id, version, readiness}` as the packet skill returns."""
        ctx = StepContext(
            user_id=user_id, run_id=run_id, thread_id=thread_id,
            step_id=f"{run_id}-{prefix}handoff", agent=AGENT, phase="handoff",
        )  # fmt: skip
        ids: list[str] = []
        notes: list[str] = []
        asked: list[str] = []
        for p in packets:
            if p["candidate"] not in ask_for:
                continue
            if p["readiness"] == "draft":
                notes.append(f"{p['candidate']} is a draft (fields missing): no send requested")
                continue
            packet = VersionRef(id=p["packet_id"], version=p["version"])
            row = await self._artifacts.get(user_id, packet.id, packet.version)
            if row is None:
                raise NotFound(f"packet {packet}")
            if row.status is not ArtifactStatus.CURRENT:
                notes.append(f"{p['candidate']} is unchanged and still stale: no send requested")
                continue
            # the approval binds to the versions the packet was built from
            inputs = [i for i in row.inputs if isinstance(i, VersionRef)]
            record = await self._approvals.request_send(ctx, RECIPIENT, packet, inputs)
            ids.append(record.approval_id)
            asked.append(p["candidate"])
        return Handoff(ids, notes, asked)

    async def redo(
        self, user_id: UUID, thread_id: str, run_id: str, skills: dict[str, str]
    ) -> None:
        """Run research skills again (`step name -> skill`), e.g. the matrix and the advice."""
        phases = {"feature-matrix": "compare", "recommend-next-action": "recommend"}
        for name, skill in skills.items():
            await self._step(user_id, thread_id, run_id, phases[skill], name, skill, {})

    async def _list_forms(
        self, user_id: UUID, run_id: str, name: str, forms: dict[str, list[str]]
    ) -> None:
        """The forms are saved by a tool, not by the step's own code, so the fill step does not
        list them; add them as outputs so the tracker (and a change) can see them."""
        rows = await self._steps.list_for_run(user_id, run_id)
        fill = next((s for s in reversed(rows) if s.step_id == f"{run_id}-{name}"), None)
        if fill is None:
            return
        refs: list[VersionRef] = []
        for ids in forms.values():
            for form_id in ids:
                latest = await self._artifacts.get(user_id, form_id)  # the version just saved
                if latest is None:
                    raise NotFound(f"form {form_id}")
                refs.append(VersionRef(id=form_id, version=latest.version))
        await self._steps.append(
            fill.model_copy(update={"outputs": [*fill.outputs, *refs], "seq": None})
        )

    async def _run(
        self,
        user_id: UUID,
        thread_id: str,
        run_id: str,
        phase: str,
        name: str,
        skill: str | None,
        params: Json,
        code: str | None = None,
        fallback: str | None = None,
    ) -> StepRecord:
        """One skill (or a small piece of glue code) through `CodeStep`, recorded before and
        after. With `fallback` (the reason) the tested script runs instead of the model's code
        and the step is recorded as a fallback. Returns the finished record; a bad run is a
        record with its status, not an exception."""
        ctx = StepContext(
            user_id=user_id, run_id=run_id, thread_id=thread_id, step_id=f"{run_id}-{name}",
            agent=AGENT, phase=phase,
        )  # fmt: skip
        base = StepRecord(
            step_id=ctx.step_id, run_id=run_id, thread_id=thread_id, user_id=user_id,
            agent=AGENT, phase=phase, status=StepStatus.RUNNING, started_at=self._deps.clock.now(),
            mode=self._deps.mode,
        )  # fmt: skip
        await self._steps.append(base)
        glue = (code, ["harness_sdk"]) if code else None
        state: LoopState = {
            "user_id": str(user_id),
            "thread_id": thread_id,
            "run_id": run_id,
            "message": "",
        }
        runner = self._code if fallback is None else self._script
        record, _ = await runner.run(state, ctx, base, skill, glue, params)
        update: Json = {"finished_at": self._deps.clock.now()}
        if fallback is not None:
            update |= {"code_source": CodeSource.FALLBACK, "fallback_reason": fallback}
        record = record.model_copy(update=update)
        await self._steps.append(record)
        return record

    async def _step(
        self,
        user_id: UUID,
        thread_id: str,
        run_id: str,
        phase: str,
        name: str,
        skill: str | None,
        params: Json,
        code: str | None = None,
    ) -> None:
        """A step whose failure ends the caller's work (the selection, a gap answer, a redo)."""
        record = await self._run(user_id, thread_id, run_id, phase, name, skill, params, code)
        if record.status is not StepStatus.DONE:
            raise CodeRunFailed(f"{skill or 'selection'}: {record.blocker}")


_SAVE_SELECTION = """import json
from harness_sdk import artifacts, finish
saved = artifacts.save(kind="selection", content=json.dumps(PARAMS, sort_keys=True))
finish(json.dumps(saved))
"""

_SAVE_GAP_ANSWER = """import json
from harness_sdk import artifacts, finish
from harness_sdk.client import ToolError
try:
    earlier = json.loads(artifacts.get(kind="gap-answers")["content"])["answers"]
except ToolError:
    earlier = []
same = lambda a: (a["candidate"], a["field"]) == (PARAMS["candidate"], PARAMS["field"])
answers = [a for a in earlier if not same(a)] + [PARAMS]
saved = artifacts.save(kind="gap-answers", content=json.dumps({"answers": answers}, sort_keys=True))
finish(json.dumps(saved))
"""
