# LangGraph's builder generics are partly unknown to pyright strict; the boundaries we own
# (state, results, dependencies) stay fully typed.
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportMissingTypeStubs=false
"""The root graph: a router node plus one subgraph per loaded agent (architecture 5)."""

from __future__ import annotations

import asyncio
from typing import Any, Literal
from uuid import UUID

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.errors import NodeCancelledError
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command

from harness.core.loop.deps import LoopDeps, emit
from harness.core.loop.state import LoopResult, LoopState, LoopUpdate, Outcome, PendingApproval
from harness.core.loop.turns import TurnRunner
from harness.core.router import Clarify, Router
from harness.domain.context import StepContext
from harness.domain.records import RunRecord
from harness.domain.types import EventKind, RunStatus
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
        root.add_edge(START, ROUTER)
        for name in agents.names():
            root.add_node(f"agent_{name}", self._agent_graph(agents, name))
            root.add_edge(f"agent_{name}", END)
        root.add_conditional_edges(ROUTER, self._after_route)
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
        ctx = StepContext(
            user_id=UUID(state["user_id"]),
            run_id=state["run_id"],
            thread_id=state["thread_id"],
            step_id=f"{state['run_id']}-route0",
            agent=ROUTER,
            phase="route",
        )
        outcome = await self._router.route(state["message"], ctx, state.get("history", []))
        if isinstance(outcome, Clarify):
            # Like any chat harness: the question is the assistant's reply and the turn ends.
            # The person's next message starts a new run that sees this exchange as history.
            return {"outcome": Outcome.CLARIFY.value, "reason": outcome.question}
        await emit(
            self._deps,
            ctx,
            EventKind.ROUTE_DECIDED,
            {"agent": outcome.agent, "reason": outcome.reason},
        )
        return {"agent": outcome.agent}

    @staticmethod
    def _after_route(state: LoopState) -> str:
        agent = state.get("agent")
        return f"agent_{agent}" if agent else END

    async def _saved_refs(self, user_id: UUID, run_id: str) -> list[str]:
        """Everything the run saved so far. A paused run's output holds only the root state, which
        does not carry the agent subgraph's refs, so they are read back from the step records."""
        rows = await self._deps.steps.list_for_run(user_id, run_id)
        latest = [(await self._deps.steps.history(user_id, r.step_id))[-1] for r in rows]
        return list(dict.fromkeys(str(ref) for step in latest for ref in step.outputs))

    async def start(
        self,
        user_id: UUID,
        thread_id: str,
        run_id: str,
        message: str,
        history: list[dict[str, str]] | None = None,
    ) -> LoopResult:
        """`history`: the earlier turns of the conversation, oldest first ({role, text})."""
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
        if history:
            start["history"] = history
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
        except asyncio.CancelledError:
            # Stop, or the client went away: the checkpoint is kept, so the run is not failed.
            await asyncio.shield(
                self._runs.set_status(user_id, run_id, RunStatus.STOPPED, self._clock.now())
            )
            raise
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
                request=str(out.get("message", "")),
            )
        outcome = str(out.get("outcome", Outcome.DONE.value))
        await self._runs.set_status(user_id, run_id, _status_of(outcome), self._clock.now())
        return LoopResult(
            status=outcome,
            reason=str(out.get("reason", "")),
            agent=out.get("agent"),
            gate=out.get("gate"),
            refs=list(dict.fromkeys(out.get("refs", []))),
            request=str(out.get("message", "")),
        )


def _status_of(outcome: str) -> RunStatus:
    """The run's own status is how it ended: a blocked or partial run is not done."""
    if outcome == Outcome.PARTIAL.value:
        return RunStatus.PARTIAL
    if outcome == Outcome.BLOCKED.value:
        return RunStatus.BLOCKED
    return RunStatus.DONE
