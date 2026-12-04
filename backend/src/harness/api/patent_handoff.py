"""The Patent steps only a person starts: selection, then forms, field checks, packets, approvals.

The parent loop ends the run `blocked` at the `select` gate. This service takes the person's
choice, runs the later skills through the loop's own `CodeStep`, records each as a step, and asks
for one approval per ready packet. Its state is in the stores: whether a selection is still open
is read from the step rows.
"""

from __future__ import annotations

import json
from typing import Any
from uuid import UUID

from harness.api.agui.seams import PendingInterrupt
from harness.api.chat_cards import selection_card
from harness.core.approvals import ApprovalService
from harness.core.loop import LoopDeps
from harness.core.loop.state import LoopState
from harness.core.loop.steps import step_runner
from harness.domain.context import StepContext
from harness.domain.errors import CodeRunFailed, NotFound
from harness.domain.loop import AgentManifest
from harness.domain.records import StepRecord
from harness.domain.types import ArtifactStatus, StepStatus, VersionRef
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

    def __init__(self, approval_ids: list[str], notes: list[str], asked: list[str]) -> None:
        self.approval_ids = approval_ids
        self.notes = notes
        self.asked = asked  # the candidates a send was requested for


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
        """Forms, field checks and packets for `chosen`, then one approval request for each
        ready packet of `ask_for`. A recheck calls this with a `prefix` so its steps are its own,
        with `other_forms` (forms kept as they are) so the field checks still cover them, and
        with `save_selection` off so the person's own selection is left as it is."""
        sel = {"selected": chosen}
        fill = {**sel, "save_selection": save_selection}
        filled = await self._step(
            user_id, thread_id, run_id, "prepare", prefix + "fill", "fill-disclosure-forms", fill
        )
        forms = {f["candidate"]: f["form_ids"] for f in filled["forms"]}
        await self._list_forms(user_id, run_id, prefix + "fill", forms)
        await self._step(
            user_id, thread_id, run_id, "prepare", prefix + "validate", "validate-fields",
            {"forms": {**(other_forms or {}), **forms}},
        )  # fmt: skip
        built = await self._step(
            user_id, thread_id, run_id, "packet", prefix + PACKET_STEP, "build-counsel-packet", sel
        )
        return await self.ask(user_id, thread_id, run_id, prefix, built["packets"], ask_for)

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
    ) -> Json:
        """One skill (or a small piece of glue code) through `CodeStep`, recorded before and
        after."""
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
        record, _ = await self._code.run(state, ctx, base, skill, glue, params)
        await self._steps.append(record.model_copy(update={"finished_at": self._deps.clock.now()}))
        if record.status is not StepStatus.DONE:
            raise CodeRunFailed(f"{skill or 'selection'}: {record.blocker}")
        code_run = (
            await self._deps.code_runs.get(user_id, ctx.step_id, record.code_hash)
            if record.code_hash
            else None
        )
        if code_run is None or code_run.result is None:
            raise CodeRunFailed(f"step {ctx.step_id} has no stored result")
        result: Json = json.loads(code_run.result)
        return result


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
