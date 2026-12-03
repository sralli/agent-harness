"""FastAPI routes: POST /agui (SSE stream) and GET /runs/{run_id}/history."""

from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Annotated
from uuid import UUID

from ag_ui.core import RunAgentInput
from ag_ui.encoder import EventEncoder
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse

from harness.api.agui.history import MODE_UNKNOWN, RunHistory, RunHistoryReader
from harness.api.agui.service import AguiService
from harness.api.change_command import CHANGES_AGENT
from harness.domain.errors import NotFound
from harness.domain.types import Unknown
from harness.ports import ArtifactStore, RunStore, StepStore, ToolCallLog


def build_history_router(
    steps: StepStore,
    runs: RunStore,
    tool_calls: ToolCallLog,
    artifacts: ArtifactStore,
    current_user: Callable[..., UUID | Awaitable[UUID]],
    mode: str | Unknown = MODE_UNKNOWN,
) -> APIRouter:
    """GET /runs/{run_id}/history on its own, for an app that has no root graph yet."""
    reader = RunHistoryReader(steps, tool_calls, artifacts, runs, mode)
    router = APIRouter()
    user_dep = Depends(current_user)

    @router.get("/runs/{run_id}/history")
    async def history(  # pyright: ignore[reportUnusedFunction]
        run_id: str, user_id: Annotated[UUID, user_dep]
    ) -> RunHistory:
        run = await runs.get(user_id, run_id)
        if run is None:
            raise HTTPException(status_code=404, detail="run not found")
        if run.agent == CHANGES_AGENT:  # a change command: show the thread's work as it stands
            thread = [r.run_id for r in await runs.list_for_thread(user_id, run.thread_id)]
            return await reader.read_thread(user_id, [r for r in thread if r != run_id], run_id)
        return await reader.read(user_id, run_id)

    return router


def build_router(
    service: AguiService,
    steps: StepStore,
    runs: RunStore,
    tool_calls: ToolCallLog,
    artifacts: ArtifactStore,
    current_user: Callable[..., UUID | Awaitable[UUID]],
    mode: str | Unknown = MODE_UNKNOWN,
) -> APIRouter:
    router = APIRouter()
    user_dep = Depends(current_user)

    @router.post("/agui")
    async def agui(  # pyright: ignore[reportUnusedFunction]
        body: RunAgentInput, request: Request, user_id: Annotated[UUID, user_dep]
    ) -> StreamingResponse:
        try:
            await service.authorize(user_id, body.thread_id)
        except NotFound as error:
            raise HTTPException(status_code=404, detail="thread not found") from error
        encoder = EventEncoder(accept=request.headers.get("accept", "text/event-stream"))

        async def body_stream() -> AsyncIterator[str]:
            async for event in service.stream(user_id, body):
                yield encoder.encode(event)

        return StreamingResponse(body_stream(), media_type=encoder.get_content_type())

    router.include_router(
        build_history_router(steps, runs, tool_calls, artifacts, current_user, mode)
    )

    return router
