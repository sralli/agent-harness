"""FastAPI routes: POST /agui (SSE stream), GET /runs/{run_id}/history and GET /artifacts/{id}."""

from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Annotated
from uuid import UUID

from ag_ui.core import RunAgentInput
from ag_ui.encoder import EventEncoder
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response, StreamingResponse

from harness.api.agui.history import (
    MODE_UNKNOWN,
    ArtifactDetail,
    ArtifactReader,
    RunHistory,
    RunHistoryReader,
)
from harness.api.agui.service import AguiService
from harness.api.agui.sse import HEARTBEAT_SECONDS, STREAM_HEADERS, with_heartbeat
from harness.api.capabilities import Capabilities, CapabilitiesCard
from harness.api.change_command import CHANGES_AGENT
from harness.api.documents.download import DocumentDownload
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
    capabilities: Capabilities | None = None,
) -> APIRouter:
    """GET /runs/{run_id}/history on its own, for an app that has no root graph yet."""
    reader = RunHistoryReader(steps, tool_calls, artifacts, runs, mode, capabilities)
    artifact_reader = ArtifactReader(artifacts)
    downloads = DocumentDownload(artifacts)
    router = APIRouter()
    user_dep = Depends(current_user)

    @router.get("/runs/{run_id}/history")
    async def history(  # pyright: ignore[reportUnusedFunction]
        run_id: str, user_id: Annotated[UUID, user_dep]
    ) -> RunHistory:
        run = await runs.get(user_id, run_id)
        if run is None:
            raise HTTPException(status_code=404, detail="run not found")
        own = await reader.read(user_id, run_id)
        if run.agent == CHANGES_AGENT or not own.steps:
            # A change command, or a reply with no work of its own (a router question): show the
            # thread's work as it stands, so the inspector keeps the earlier runs.
            thread = [r.run_id for r in await runs.list_for_thread(user_id, run.thread_id)]
            others = [r for r in thread if r != run_id]
            if others or run.agent == CHANGES_AGENT:
                return await reader.read_thread(user_id, others, run_id)
        return own

    @router.get("/artifacts/{artifact_id}")
    async def artifact(  # pyright: ignore[reportUnusedFunction]
        artifact_id: str, user_id: Annotated[UUID, user_dep], version: int | None = None
    ) -> ArtifactDetail:
        try:
            return await artifact_reader.read(user_id, artifact_id, version)
        except NotFound as exc:  # another user's artifact looks the same as a missing one
            raise HTTPException(status_code=404, detail="artifact not found") from exc

    @router.get("/artifacts/{artifact_id}/download")
    async def download(  # pyright: ignore[reportUnusedFunction]
        artifact_id: str, user_id: Annotated[UUID, user_dep], version: int | None = None
    ) -> Response:
        """A document as a Markdown file. Only its owner can fetch it."""
        try:
            file = await downloads.read(user_id, artifact_id, version)
        except NotFound as exc:  # another user's document looks the same as a missing one
            raise HTTPException(status_code=404, detail="document not found") from exc
        return Response(
            content=file.text,
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{file.name}"'},
        )

    return router


def build_router(
    service: AguiService,
    steps: StepStore,
    runs: RunStore,
    tool_calls: ToolCallLog,
    artifacts: ArtifactStore,
    current_user: Callable[..., UUID | Awaitable[UUID]],
    mode: str | Unknown = MODE_UNKNOWN,
    capabilities: Capabilities | None = None,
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

        return StreamingResponse(
            with_heartbeat(body_stream(), HEARTBEAT_SECONDS),
            media_type=encoder.get_content_type(),
            headers=STREAM_HEADERS,
        )

    @router.post("/agui/runs/{run_id}/stop", status_code=204)
    async def stop(  # pyright: ignore[reportUnusedFunction]
        run_id: str, user_id: Annotated[UUID, user_dep]
    ) -> None:
        """Stop a run this process is working on. Its text so far stays and it can be resumed."""
        try:
            service.stop(user_id, run_id)
        except NotFound as error:
            raise HTTPException(status_code=404, detail="run not found") from error

    router.include_router(
        build_history_router(steps, runs, tool_calls, artifacts, current_user, mode, capabilities)
    )

    if capabilities is not None:

        @router.get("/agents")
        async def agents(  # pyright: ignore[reportUnusedFunction]
            _user_id: Annotated[UUID, user_dep],
        ) -> CapabilitiesCard:
            """What each registered agent can do: the welcome card, read from the manifests."""
            return capabilities.card()

    return router
