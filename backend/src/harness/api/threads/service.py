"""The thread list: what a person sees in the sidebar, and create, rename and delete."""

from __future__ import annotations

import asyncio
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel

from harness.api.agui.seams import RootGraph
from harness.domain.errors import BadChatName, NotFound
from harness.domain.records import RunRecord
from harness.domain.threads import ThreadRecord
from harness.domain.types import RunStatus, Unknown
from harness.ports import Clock, IdFactory, RunStore, StepStore, ThreadStore

MAX_RENAME = 120
NO_RUN = Unknown(reason="no run has started in this thread")

# What the sidebar says about a thread: the status of its newest run.
STATUS_OF = {
    RunStatus.RUNNING: "running",
    RunStatus.PAUSED: "waiting",
    RunStatus.DONE: "done",
    RunStatus.PARTIAL: "partial",
    RunStatus.BLOCKED: "blocked",
    RunStatus.STOPPED: "stopped",
    RunStatus.FAILED: "failed",
    RunStatus.CRASHED: "failed",
}


class ThreadView(BaseModel):
    id: str
    title: str
    created_at: datetime
    updated_at: datetime
    agent: str | Unknown  # the agent of the newest run
    status: str  # new, running, waiting, done, partial, blocked, stopped or failed


class ThreadList:
    """Every call takes the signed-in person; another person's thread is NotFound."""

    def __init__(
        self,
        threads: ThreadStore,
        runs: RunStore,
        steps: StepStore,
        graph: RootGraph,
        ids: IdFactory,
        clock: Clock,
    ) -> None:
        self._steps = steps
        self._graph = graph
        self._threads = threads
        self._runs = runs
        self._ids = ids
        self._clock = clock

    async def list(self, user_id: UUID) -> list[ThreadView]:
        newest = {r.thread_id: r for r in await self._runs.list_for_user(user_id)}  # oldest first
        mine = await self._threads.list_for_user(user_id)
        return list(
            await asyncio.gather(*(self._view(user_id, t, newest.get(t.thread_id)) for t in mine))
        )

    async def create(self, user_id: UUID) -> ThreadView:
        record = await self._threads.create(user_id, self._ids.new_id("thread"), self._clock.now())
        return await self._view(user_id, record, None)

    async def read(self, user_id: UUID, thread_id: str) -> ThreadView:
        record = await self._threads.get(user_id, thread_id)
        if record is None:
            raise NotFound(f"thread {thread_id}")
        runs = await self._runs.list_for_thread(user_id, thread_id)
        return await self._view(user_id, record, runs[-1] if runs else None)

    async def rename(self, user_id: UUID, thread_id: str, title: str) -> ThreadView:
        folded = " ".join(title.split())
        if folded == "" or len(folded) > MAX_RENAME:
            raise BadChatName(f"a chat name is 1 to {MAX_RENAME} characters")
        if not await self._threads.rename(user_id, thread_id, folded):
            raise NotFound(f"thread {thread_id}")
        return await self.read(user_id, thread_id)

    async def delete(self, user_id: UUID, thread_id: str) -> None:
        """Hide the thread from this person's list. Its runs, outputs and audit trail stay."""
        if not await self._threads.hide(user_id, thread_id, self._clock.now()):
            raise NotFound(f"thread {thread_id}")

    async def _view(self, user_id: UUID, thread: ThreadRecord, run: RunRecord | None) -> ThreadView:
        status, agent = "new", NO_RUN
        if run is not None:
            # A card is how the graph pauses (the run row says done), so ask for the open one.
            waiting = await self._graph.pending_interrupt(user_id, thread.thread_id) is not None
            status = "waiting" if waiting else STATUS_OF[run.status]
            steps = await self._steps.list_for_run(user_id, run.run_id)
            agent = steps[-1].agent if steps else run.agent  # the agent that did the work
        return ThreadView(
            id=thread.thread_id,
            title=thread.title,
            created_at=thread.created_at,
            updated_at=thread.updated_at,
            agent=agent,
            status=status,
        )
