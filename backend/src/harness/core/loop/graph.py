# LangGraph's builder generics are partly unknown to pyright strict; the boundaries we own
# (state, results, dependencies) stay fully typed.
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportMissingTypeStubs=false
"""The root graph: a router node plus one subgraph per loaded agent (architecture 5)."""

from __future__ import annotations

from typing import Any, Literal
from uuid import UUID

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.errors import NodeCancelledError
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command, interrupt

from harness.core.loop.deps import LoopDeps, emit
from harness.core.loop.state import LoopResult, LoopState, LoopUpdate, Outcome, PendingApproval
from harness.core.loop.turns import TurnRunner
from harness.core.router import Clarify, Router
from harness.domain.context import StepContext
from harness.domain.records import RunRecord, StepRecord
from harness.domain.types import EventKind, RunStatus, StepStatus
from harness.ports import AgentRegistry, Clock, RunStore

ROUTER = "router"
_RECURSION = 1000  # the real bound is MAX_MODEL_TURNS plus retries, not LangGraph's default


def _approval_of(value: dict[str, Any]) -> PendingApproval | None:  # Any: pending question JSON
    raw = value.get("approval")
    return PendingApproval.model_validate(raw) if raw else None


class ParentLoop:
    def __init__(
        self,
        deps: LoopDeps,
        agents: AgentRegistry,
        router: Router,
        runs: RunStore,
        checkpointer: BaseCheckpointSaver[Any],  # Any: LangGraph's checkpoint type
        clock: Clock,
    ) -> None:
        self._runs = runs
        self._clock = clock
        self._router = router
        self._deps = deps
        root: StateGraph[LoopState, None, LoopState, LoopState] = StateGraph(LoopState)
        root.add_node(ROUTER, self._route)
        root.add_node("clarify", self._clarify)
        root.add_edge(START, ROUTER)
        for name in agents.names():
            root.add_node(f"agent_{name}", self._agent_graph(agents, name))
            root.add_edge(f"agent_{name}", END)
        root.add_conditional_edges(ROUTER, self._after_route)
        root.add_edge("clarify", ROUTER)
        self._graph = root.compile(checkpointer=checkpointer)

    def _agent_graph(
        self, agents: AgentRegistry, name: str
    ) -> CompiledStateGraph[LoopState, None, LoopState, LoopState]:
        runner = TurnRunner(self._deps, agents.get(name))
        sub: StateGraph[LoopState, None, LoopState, LoopState] = StateGraph(LoopState)
        sub.add_node("turn", runner.turn)
        sub.add_node("ask", runner.answer)
        sub.add_edge(START, "turn")

        def after_turn(state: LoopState) -> Literal["ask", "turn", "__end__"]:
            if state.get("outcome", Outcome.RUNNING.value) != Outcome.RUNNING.value:
                return "__end__"
            return "ask" if state.get("pending") else "turn"

        sub.add_conditional_edges("turn", after_turn)

        def after_ask(state: LoopState) -> Literal["ask", "turn"]:
            return "ask" if state.get("pending") else "turn"  # a non-decision asks again

        sub.add_conditional_edges("ask", after_ask)
        return sub.compile()

    async def _route(self, state: LoopState) -> LoopUpdate:
        message = " ".join([state["message"], *state.get("answers", [])])
        ctx = StepContext(
            user_id=UUID(state["user_id"]),
            run_id=state["run_id"],
            thread_id=state["thread_id"],
            step_id=f"{state['run_id']}-route{len(state.get('answers', []))}",
            agent=ROUTER,
            phase="route",
        )
        outcome = await self._router.route(message, ctx)
        if isinstance(outcome, Clarify):
            return {"pending": {"question": outcome.question, "options": []}}
        await emit(
            self._deps,
            ctx,
            EventKind.ROUTE_DECIDED,
            {"agent": outcome.agent, "reason": outcome.reason},
        )
        return {"agent": outcome.agent, "pending": None}

    async def _clarify(self, state: LoopState) -> LoopUpdate:
        """Pause on the router's question; resume with the answer. A WAITING step stands for the
        question until it is answered, so the chat can show it again after a restart. LangGraph
        re-runs this node from the top on resume, so writing the step is done only once."""
        pending = state.get("pending")
        assert pending is not None
        user = UUID(state["user_id"])
        answers = state.get("answers", [])
        step_id = f"{state['run_id']}-route{len(answers)}-ask"
        if not await self._deps.steps.history(user, step_id):
            await self._deps.steps.append(
                StepRecord(
                    step_id=step_id, run_id=state["run_id"], thread_id=state["thread_id"],
                    user_id=user, agent=ROUTER, phase="route", status=StepStatus.WAITING,
                    blocker=str(pending["question"]), next_action="ask_user",
                    started_at=self._clock.now(), mode=self._deps.mode,
                )
            )  # fmt: skip
        answer = interrupt(pending)
        last = (await self._deps.steps.history(user, step_id))[-1]
        if last.status is StepStatus.WAITING:
            await self._deps.steps.append(
                last.model_copy(
                    update={
                        "status": StepStatus.DONE, "blocker": None, "next_action": "decide",
                        "finished_at": self._clock.now(), "seq": None,
                    }
                )
            )  # fmt: skip
        return {"answers": [*answers, str(answer)], "pending": None}

    @staticmethod
    def _after_route(state: LoopState) -> str:
        agent = state.get("agent")
        return f"agent_{agent}" if agent else "clarify"

    async def _saved_refs(self, user_id: UUID, run_id: str) -> list[str]:
        """Everything the run saved so far. A paused run's output holds only the root state, which
        does not carry the agent subgraph's refs, so they are read back from the step records."""
        rows = await self._deps.steps.list_for_run(user_id, run_id)
        latest = [(await self._deps.steps.history(user_id, r.step_id))[-1] for r in rows]
        return list(dict.fromkeys(str(ref) for step in latest for ref in step.outputs))

    async def start(self, user_id: UUID, thread_id: str, run_id: str, message: str) -> LoopResult:
        now = self._clock.now()
        await self._runs.put(
            RunRecord(
                run_id=run_id,
                thread_id=thread_id,
                user_id=user_id,
                agent=ROUTER,
                status=RunStatus.RUNNING,
                mode=self._deps.mode,
                created_at=now,
                updated_at=now,
            )
        )
        start: LoopState = {
            "user_id": str(user_id),
            "thread_id": thread_id,
            "run_id": run_id,
            "message": message,
        }
        return await self._drive(user_id, run_id, start)

    async def resume(self, user_id: UUID, run_id: str, answer: str) -> LoopResult:
        """Answer the question a paused run is waiting on."""
        await self._runs.set_status(user_id, run_id, RunStatus.RUNNING, self._clock.now())
        return await self._drive(user_id, run_id, Command(resume=answer))

    async def _drive(
        self, user_id: UUID, run_id: str, payload: LoopState | Command[Any]
    ) -> LoopResult:  # Any: resume value
        config: Any = {
            "configurable": {"thread_id": run_id},
            "recursion_limit": _RECURSION,
        }  # Any: RunnableConfig
        try:
            out: Any = await self._graph.ainvoke(
                payload, config, durability="sync"
            )  # Any: state dict
        except NodeCancelledError:
            raise  # a cancelled turn is not a failure: the run stays resumable for recovery
        except Exception:
            await self._runs.set_status(user_id, run_id, RunStatus.FAILED, self._clock.now())
            raise
        interrupts = out.get("__interrupt__")
        if interrupts:
            await self._runs.set_status(user_id, run_id, RunStatus.PAUSED, self._clock.now())
            value: dict[str, Any] = interrupts[0].value  # Any: the pending question JSON
            return LoopResult(
                status="paused",
                question=str(value["question"]),
                options=[str(o) for o in value.get("options", [])],
                approval=_approval_of(value),
                agent=out.get("agent"),
                refs=await self._saved_refs(user_id, run_id),
            )
        await self._runs.set_status(user_id, run_id, RunStatus.DONE, self._clock.now())
        return LoopResult(
            status=str(out.get("outcome", Outcome.DONE.value)),
            reason=str(out.get("reason", "")),
            agent=out.get("agent"),
            gate=out.get("gate"),
            refs=list(dict.fromkeys(out.get("refs", []))),
        )
