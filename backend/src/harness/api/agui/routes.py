"""FastAPI routes: POST /agui (SSE stream) and GET /runs/{run_id}/history."""

from collections.abc import AsyncIterator, Callable
from typing import Annotated, Any
from uuid import UUID

from ag_ui.core import RunAgentInput
from ag_ui.encoder import EventEncoder
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse

from harness.api.agui.mapping import step_view
from harness.api.agui.service import AguiService
from harness.domain.errors import PermissionDenied
from harness.ports import RunStore, StepStore


def build_router(
    service: AguiService, steps: StepStore, runs: RunStore, current_user: Callable[..., UUID]
) -> APIRouter:
    router = APIRouter()
    user_dep = Depends(current_user)

    @router.post("/agui")
    async def agui(  # pyright: ignore[reportUnusedFunction]
        body: RunAgentInput, request: Request, user_id: Annotated[UUID, user_dep]
    ) -> StreamingResponse:
        try:
            await service.authorize(user_id, body.thread_id)
        except PermissionDenied as error:
            raise HTTPException(status_code=403, detail=str(error)) from error
        encoder = EventEncoder(accept=request.headers.get("accept", "text/event-stream"))

        async def body_stream() -> AsyncIterator[str]:
            async for event in service.stream(user_id, body):
                yield encoder.encode(event)

        return StreamingResponse(body_stream(), media_type=encoder.get_content_type())

    @router.get("/runs/{run_id}/history")
    async def history(  # pyright: ignore[reportUnusedFunction]
        run_id: str, user_id: Annotated[UUID, user_dep]
    ) -> dict[str, Any]:  # Any: JSON body, same shape as STATE_SNAPSHOT
        if await runs.get(user_id, run_id) is None:
            raise HTTPException(status_code=404, detail="run not found")
        rows = await steps.list_for_run(user_id, run_id)
        return {"run_id": run_id, "steps": {s.step_id: step_view(s) for s in rows}}

    return router
