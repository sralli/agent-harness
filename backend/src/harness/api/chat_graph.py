"""The root graph behind POST /agui: the parent loop plus the Patent agent's person-only steps.

The parent loop ends the Patent run `blocked` at the `select` gate: only a person may choose
candidates. This class turns that into a selection form, then runs prepare and packet skills for
the chosen candidates and raises one approval card per ready packet (through `ApprovalService`,
as the handoff step will). It holds no state a restart needs: the stores hold the records, and
the open card is kept per thread in memory.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from pydantic import JsonValue

from harness.api.agui.seams import (
    AskInterrupt,
    CustomSignal,
    GraphSignal,
    PendingInterrupt,
    TextReply,
)
from harness.api.chat_tables import competitor_table
from harness.core.approvals import ApprovalService, Decision, SendOnce, SendState
from harness.core.loop import LoopResult, ParentLoop
from harness.core.skills import SkillResolver
from harness.domain.context import StepContext
from harness.domain.errors import HarnessError
from harness.domain.records import ApprovalRecord, StepRecord
from harness.domain.results import Limits
from harness.domain.types import ApprovalStatus, CodeRunStatus, StepStatus, VersionRef
from harness.ports import ApprovalStore, ArtifactStore, Clock, IdFactory, SandboxPort, StepStore

type Json = dict[str, Any]  # Any: JSON from skills and cards

AGENT = "patent"
SELECT_GATE = "missing: selection"
RECIPIENT = "counsel"
LIMITS = Limits(max_sdk_calls=80, wall_seconds=30, cpu_seconds=20)


class BadAnswer(HarnessError):
    """The person's answer does not fit the open card."""


@dataclass
class _Open:
    """The card a thread is waiting on, and what the answer to it means."""

    pending: PendingInterrupt
    kind: str  # "loop_question" | "select" | "approval"
    queue: list[str] = field(default_factory=lambda: [])  # approval ids still to ask


def _card(
    run_id: str, interrupt_id: str, reason: str, message: str | None, payload: Json
) -> PendingInterrupt:
    return PendingInterrupt(
        run_id=run_id,
        interrupt_id=interrupt_id,
        reason="question" if reason == "question" else "approval",
        message=message,
        payload=payload,
    )


def question_schema(options: list[str]) -> Json:
    field_: Json = {"type": "string", "title": "Answer"}
    if options:
        field_["enum"] = options
    return {"type": "object", "properties": {"answer": field_}, "required": ["answer"]}


def selection_schema(candidates: list[str]) -> Json:
    return {
        "type": "object",
        "properties": {
            "first": {"type": "string", "title": "First candidate", "enum": candidates},
            "second": {"type": "string", "title": "Second candidate", "enum": candidates},
        },
        "required": ["first"],
    }


def _answer_object(answer: JsonValue) -> Json:
    """The structured answer a card sends, or the plain text typed into the chat."""
    if isinstance(answer, str):
        return {"answer": answer}
    if isinstance(answer, dict):
        inner = answer.get("answer")
        if answer.get("kind") == "answer" and isinstance(inner, dict):
            return dict(inner)
        return dict(answer)
    raise BadAnswer("the answer must be text or a form")


class ChatGraph:
    def __init__(
        self,
        loop: ParentLoop,
        resolver: SkillResolver,
        sandbox: SandboxPort,
        steps: StepStore,
        artifacts: ArtifactStore,
        approvals: ApprovalService,
        approval_rows: ApprovalStore,
        sender: SendOnce,
        clock: Clock,
        ids: IdFactory,
    ) -> None:
        self._loop = loop
        self._resolver = resolver
        self._sandbox = sandbox
        self._steps = steps
        self._artifacts = artifacts
        self._approvals = approvals
        self._approval_rows = approval_rows
        self._sender = sender
        self._clock = clock
        self._ids = ids
        self._open: dict[tuple[UUID, str], _Open] = {}

    # --- RootGraph -----------------------------------------------------------------

    async def pending_interrupt(self, user_id: UUID, thread_id: str) -> PendingInterrupt | None:
        entry = self._open.get((user_id, thread_id))
        return entry.pending if entry else None

    async def start(
        self, user_id: UUID, thread_id: str, run_id: str, message: str
    ) -> AsyncIterator[GraphSignal]:
        result = await self._loop.start(user_id, thread_id, run_id, message)
        async for signal in self._after_loop(user_id, thread_id, run_id, result):
            yield signal

    async def resume(
        self, user_id: UUID, pending: PendingInterrupt, answer: JsonValue
    ) -> AsyncIterator[GraphSignal]:
        thread_id = await self._thread_of(user_id, pending)
        entry = self._open.get((user_id, thread_id))
        if entry is None or entry.pending.interrupt_id != pending.interrupt_id:
            raise BadAnswer("that question is no longer open")
        match entry.kind:
            case "loop_question":
                text = str(_answer_object(answer).get("answer", "")).strip()
                if not text:
                    raise BadAnswer("an answer is required")
                del self._open[(user_id, thread_id)]
                result = await self._loop.resume(user_id, pending.run_id, text)
                async for signal in self._after_loop(user_id, thread_id, pending.run_id, result):
                    yield signal
            case "select":
                async for signal in self._select(user_id, thread_id, entry, answer):
                    yield signal
            case _:
                async for signal in self._decide(user_id, thread_id, entry, answer):
                    yield signal

    async def _thread_of(self, user_id: UUID, pending: PendingInterrupt) -> str:
        for (user, thread), entry in self._open.items():
            if user == user_id and entry.pending.interrupt_id == pending.interrupt_id:
                return thread
        raise BadAnswer("that question is no longer open")

    # --- after the loop ------------------------------------------------------------

    async def _after_loop(
        self, user_id: UUID, thread_id: str, run_id: str, result: LoopResult
    ) -> AsyncIterator[GraphSignal]:
        if result.status == "paused" and result.question is not None:
            card = _card(
                run_id,
                self._ids.new_id("int"),
                "question",
                result.question,
                {"response_schema": question_schema(result.options)},
            )
            self._open[(user_id, thread_id)] = _Open(card, "loop_question")
            yield AskInterrupt(interrupt=card)
            return
        if result.agent == AGENT and SELECT_GATE in result.reason:
            candidates = await self._candidates(user_id, result)
            if candidates:
                card = _card(
                    run_id,
                    self._ids.new_id("int"),
                    "question",
                    "Which candidates should go to counsel? Only a person may choose.",
                    {"response_schema": selection_schema(candidates)},
                )
                self._open[(user_id, thread_id)] = _Open(card, "select")
                yield AskInterrupt(interrupt=card)
                return
        if result.agent == "research":
            table = await competitor_table(self._artifacts, user_id, result.refs)
            if table is not None:
                yield CustomSignal(name="table.competitors", value=table)
        head = result.reason.strip().splitlines()[0][:160] if result.reason.strip() else ""
        suffix = f" ({head})" if head else ""
        yield self._say(
            f"The {result.agent} run ended {result.status}{suffix}; "
            f"{len(result.refs)} artifacts saved."
        )

    async def _candidates(self, user_id: UUID, result: LoopResult) -> list[str]:
        """INV ids of the invention records this run saved."""
        found: list[str] = []
        for ref_text in result.refs:
            ident, _, version = ref_text.rpartition("@")
            row = await self._artifacts.get(user_id, ident, int(version))
            if row is not None and row.kind.startswith("invention-record-"):
                found.append(row.kind.removeprefix("invention-record-").upper())
        return sorted(dict.fromkeys(found))

    # --- selection, prepare, packet ------------------------------------------------

    async def _select(
        self, user_id: UUID, thread_id: str, entry: _Open, answer: JsonValue
    ) -> AsyncIterator[GraphSignal]:
        run_id = entry.pending.run_id
        form = _answer_object(answer)
        allowed = entry.pending.payload["response_schema"]["properties"]["first"]["enum"]
        chosen = [str(form[k]) for k in ("first", "second") if form.get(k)]
        chosen = list(dict.fromkeys(chosen))
        if not chosen or any(c not in allowed for c in chosen):
            raise BadAnswer("choose one or two of the listed candidates")
        del self._open[(user_id, thread_id)]
        ctx = self._ctx(user_id, thread_id, run_id, "select", "select")
        await self._skill_step(ctx, "selection", None, {"selected": chosen}, glue=True)
        pctx = self._ctx(user_id, thread_id, run_id, "prepare", "prepare")
        filled = await self._skill_step(pctx, "fill-disclosure-forms", "fill", {"selected": chosen})
        forms = {f["candidate"]: f["form_ids"] for f in filled["forms"]}
        await self._skill_step(pctx, "validate-fields", "validate", {"forms": forms})
        gctx = self._ctx(user_id, thread_id, run_id, "packet", "packet")
        built = await self._skill_step(gctx, "build-counsel-packet", "packet", {"selected": chosen})
        queue: list[str] = []
        notes: list[str] = []
        hctx = self._ctx(user_id, thread_id, run_id, "handoff", "handoff")
        for p in built["packets"]:
            if p["readiness"] == "draft":
                notes.append(f"{p['candidate']} is a draft (fields missing): no send requested")
                continue
            packet = VersionRef(id=p["packet_id"], version=p["version"])
            record = await self._approvals.request_send(hctx, RECIPIENT, packet, [])
            queue.append(record.approval_id)
        yield self._say(
            f"Selected {', '.join(chosen)}. Forms, field checks and packets are built. "
            + ("; ".join(notes) if notes else "")
        )
        async for signal in self._next_approval(user_id, thread_id, run_id, queue):
            yield signal

    def _ctx(
        self, user_id: UUID, thread_id: str, run_id: str, step: str, phase: str
    ) -> StepContext:
        return StepContext(
            user_id=user_id,
            run_id=run_id,
            thread_id=thread_id,
            step_id=f"{run_id}-{step}",
            agent=AGENT,
            phase=phase,
        )

    async def _skill_step(
        self,
        ctx: StepContext,
        name: str,
        step: str | None,
        params: Json,
        glue: bool = False,
    ) -> Json:
        """Run one skill (or the selection save) in the sandbox and record it as a step."""
        step_ctx = ctx.model_copy(update={"step_id": f"{ctx.step_id}-{step or name}"})
        started = self._clock.now()
        if glue:
            body = (
                "import json\nfrom harness_sdk import artifacts, finish\n"
                "saved = artifacts.save(kind='selection', "
                f"content=json.dumps({params!r}, sort_keys=True))\nfinish(json.dumps(saved))\n"
            )
            code, tools, ref = body, ("artifacts.save",), None
        else:
            resolved = self._resolver.resolve(AGENT, name)
            code = f"PARAMS = {params!r}\n" + resolved.skill.script
            tools, ref = resolved.allowed_tools, resolved.ref
        out = await self._sandbox.run(step_ctx, code, ["harness_sdk"], LIMITS, tools)
        refs: list[VersionRef] = []
        for call in out.calls:
            data = call.result.data
            if "artifact_id" in data and "version" in data:
                refs.append(VersionRef(id=str(data["artifact_id"]), version=int(data["version"])))
        ok = out.status is CodeRunStatus.OK and out.result is not None
        await self._steps.append(
            StepRecord(
                step_id=step_ctx.step_id,
                run_id=ctx.run_id,
                thread_id=ctx.thread_id,
                user_id=ctx.user_id,
                agent=AGENT,
                phase=ctx.phase,
                skill=ref,
                status=StepStatus.DONE if ok else StepStatus.FAILED,
                blocker=None if ok else (out.error or out.status.value),
                outputs=refs,
                code_hash=out.code_hash,
                started_at=started,
                finished_at=self._clock.now(),
            )
        )
        if not ok or out.result is None:
            raise BadAnswer(f"{name} ended {out.status.value}: {out.error}")
        result: Json = json.loads(out.result)
        return result

    # --- approvals -----------------------------------------------------------------

    async def _next_approval(
        self, user_id: UUID, thread_id: str, run_id: str, queue: list[str]
    ) -> AsyncIterator[GraphSignal]:
        """Ask for the first approval in the queue, or end the run when none is left."""
        while queue:
            record = await self._approval_rows.get(user_id, queue[0])
            if record is not None and record.status is ApprovalStatus.PENDING:
                card = _card(
                    run_id,
                    self._ids.new_id("int"),
                    "approval",
                    f"Send {record.packet_id} v{record.packet_version} to {record.recipient}?",
                    _approval_payload(record),
                )
                self._open[(user_id, thread_id)] = _Open(card, "approval", queue)
                yield AskInterrupt(interrupt=card)
                return
            queue.pop(0)
        yield self._say("Nothing more is waiting for approval.")

    async def _decide(
        self, user_id: UUID, thread_id: str, entry: _Open, answer: JsonValue
    ) -> AsyncIterator[GraphSignal]:
        if not isinstance(answer, dict) or answer.get("kind") != "approval":
            raise BadAnswer("use Approve, Reject or Edit on the approval card")
        meta = entry.pending.payload
        if answer.get("approvalId") != meta["approval_id"]:
            raise BadAnswer("the approval id does not match the open card")
        fingerprint = str(answer.get("fingerprint", ""))
        decision = answer.get("decision")
        run_id = entry.pending.run_id
        queue = entry.queue
        del self._open[(user_id, thread_id)]
        if decision == "edit":
            edited = answer.get("editedArgs")
            recipient = str(edited.get("recipient", "")) if isinstance(edited, dict) else ""
            result = await self._approvals.edit(
                user_id, meta["approval_id"], fingerprint, recipient
            )
            queue.pop(0)
            if result.replacement is not None:
                queue.insert(0, result.replacement.approval_id)
            yield self._say(f"Edited: the old request is cancelled; a new one asks {recipient}.")
        elif decision == "approve":
            await self._approvals.decide(
                user_id, meta["approval_id"], fingerprint, Decision.APPROVE
            )
            sent = await self._sender.send(user_id, meta["approval_id"])
            queue.pop(0)
            word = "Sent" if sent.state is SendState.SENT else f"Not sent ({sent.reason})"
            yield self._say(
                f"{word}: {meta['packet_id']} v{meta['packet_version']}; "
                f"delivery {sent.delivery_id}."
            )
        elif decision == "reject":
            await self._approvals.decide(user_id, meta["approval_id"], fingerprint, Decision.REJECT)
            queue.pop(0)
            yield self._say("Rejected: nothing was sent.")
        else:
            raise BadAnswer("decision must be approve, reject or edit")
        async for signal in self._next_approval(user_id, thread_id, run_id, queue):
            yield signal

    def _say(self, text: str) -> TextReply:
        return TextReply(message_id=self._ids.new_id("msg"), text=text.strip())


def _approval_payload(record: ApprovalRecord) -> Json:
    return {
        "approval_id": record.approval_id,
        "fingerprint": record.fingerprint,
        "tool": record.tool,
        "recipient": record.recipient,
        "packet_id": record.packet_id,
        "packet_version": record.packet_version,
        "args": {"packet": f"{record.packet_id}@{record.packet_version}"},
    }
