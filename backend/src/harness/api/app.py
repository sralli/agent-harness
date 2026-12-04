"""The FastAPI app factory. Everything is built from `Settings` through `wiring`.

Run it with `uvicorn --factory harness.api.app:create_app_from_env`; there is no module-level
app object.

Mounted: /auth/register, /auth/login, POST /agui (the real parent loop, router, agents, skills,
tool door, approvals and tracker events; model by HARNESS_MODEL_MODE: fake, replay or live) and
GET /runs/{run_id}/history. The chat stack keeps runs, steps, artifacts, approvals, the send
ledger, the mock counsel firm and the LangGraph checkpoint in Postgres, so a restart loses
nothing; the lifespan runs boot recovery before the first request (a send left in `intent` is
settled by asking the firm by key). Logins live in Postgres too.

Users live in Postgres (FastAPI Users on SQLAlchemy), so a database URL is required; there is
no in-memory user store to fall back to.
"""

from __future__ import annotations

import os
from collections.abc import AsyncGenerator, Mapping
from contextlib import asynccontextmanager

from fastapi import FastAPI

from harness.adapters.auth.ownership import PgThreadOwners
from harness.adapters.auth.users import UserSessions
from harness.adapters.postgres import Database
from harness.adapters.postgres_threads import PgThreads, PgTurns
from harness.api.agui import AguiService, build_router
from harness.api.agui.run_stopper import RunStopper
from harness.api.auth_routes import Auth
from harness.api.settings import Settings
from harness.api.threads import ThreadList, ThreadMessagesReader, TurnLog, build_threads_router
from harness.api.wiring import ChatStack, build_chat


def create_app(
    settings: Settings, env: Mapping[str, str] | None = None, chat: ChatStack | None = None
) -> FastAPI:
    """`chat` lets a caller that must reach the stores (the screenshot script) pass its own."""
    sessions = UserSessions(settings.database_url)

    stack = chat or build_chat(
        settings.model_mode, os.environ if env is None else env, settings.database_url
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncGenerator[None]:
        await stack.open()
        yield
        await stack.close()
        await sessions.dispose()

    db = Database(settings.database_url)
    owners = PgThreadOwners(db)
    threads, turns = PgThreads(db), PgTurns(db)
    thread_list = ThreadList(threads, stack.runs, stack.steps, stack.graph, stack.ids, stack.clock)
    auth = Auth(sessions, owners, settings.jwt_secret.get_secret_value())
    app = FastAPI(lifespan=lifespan)
    app.include_router(auth.router())
    app.include_router(
        build_router(
            AguiService(
                stack.graph,
                stack.steps,
                owners,
                stack.buffer,
                stack.ids,
                stack.artifacts,
                stopper=RunStopper(stack.runs, stack.steps, stack.clock),
                log=TurnLog(threads, turns, stack.clock),
            ),
            stack.steps,
            stack.runs,
            stack.tool_calls,
            stack.artifacts,
            auth.current_user_id,
            stack.model_mode,
            stack.capabilities,
        )
    )
    app.include_router(
        build_threads_router(
            thread_list,
            ThreadMessagesReader(thread_list, turns, stack.runs, stack.graph),
            auth.current_user_id,
        )
    )
    return app


def create_app_from_env() -> FastAPI:
    """Factory entry for uvicorn: reads settings from the process environment."""
    return create_app(Settings.from_env(os.environ))
