"""Routes for a person's chats. Another person's thread id is a 404 on every one of them."""

from collections.abc import Awaitable, Callable
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from harness.api.threads.messages import ThreadMessages, ThreadMessagesReader
from harness.api.threads.service import ThreadList, ThreadView
from harness.domain.errors import BadChatName, NotFound


class Rename(BaseModel):
    title: str


def build_threads_router(
    threads: ThreadList,
    messages: ThreadMessagesReader,
    current_user: Callable[..., UUID | Awaitable[UUID]],
) -> APIRouter:
    router = APIRouter(prefix="/threads", tags=["threads"])
    user_dep = Depends(current_user)

    def missing(error: NotFound) -> HTTPException:
        return HTTPException(status_code=404, detail="thread not found")

    @router.get("")
    async def list_threads(  # pyright: ignore[reportUnusedFunction]
        user_id: Annotated[UUID, user_dep],
    ) -> list[ThreadView]:
        """The caller's chats, newest first."""
        return await threads.list(user_id)

    @router.post("", status_code=201)
    async def create_thread(  # pyright: ignore[reportUnusedFunction]
        user_id: Annotated[UUID, user_dep],
    ) -> ThreadView:
        """An empty chat, owned by the caller before its first message."""
        return await threads.create(user_id)

    @router.patch("/{thread_id}")
    async def rename_thread(  # pyright: ignore[reportUnusedFunction]
        thread_id: str, body: Rename, user_id: Annotated[UUID, user_dep]
    ) -> ThreadView:
        try:
            return await threads.rename(user_id, thread_id, body.title)
        except NotFound as error:
            raise missing(error) from error
        except BadChatName as error:
            raise HTTPException(status_code=422, detail=str(error)) from error

    @router.delete("/{thread_id}", status_code=204)
    async def delete_thread(  # pyright: ignore[reportUnusedFunction]
        thread_id: str, user_id: Annotated[UUID, user_dep]
    ) -> None:
        """Hide the chat from the caller's list. Runs, outputs and the audit trail stay."""
        try:
            await threads.delete(user_id, thread_id)
        except NotFound as error:
            raise missing(error) from error

    @router.get("/{thread_id}/messages")
    async def thread_messages(  # pyright: ignore[reportUnusedFunction]
        thread_id: str, user_id: Annotated[UUID, user_dep]
    ) -> ThreadMessages:
        """Every turn of the chat with its cards and documents, and the open card if any."""
        try:
            return await messages.read(user_id, thread_id)
        except NotFound as error:
            raise missing(error) from error

    return router
