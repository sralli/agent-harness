"""The FastAPI app factory. Everything is built from `Settings` through `wiring`.

Run it with `uvicorn --factory harness.api.app:create_app_from_env`; there is no module-level
app object.

Mounted now: /auth/register, /auth/login and GET /runs/{run_id}/history. POST /agui is not
mounted: it needs a `RootGraph` from WP12 (parent loop), and a stand-in would invent behaviour.
When WP12 lands, swap `build_history_router` for `build_router` here.

Users live in Postgres (FastAPI Users on SQLAlchemy), so a database URL is required; there is
no in-memory user store to fall back to.
"""

from __future__ import annotations

import os
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from harness.adapters.auth.ownership import PgThreadOwners
from harness.adapters.auth.users import UserSessions
from harness.adapters.postgres import Database
from harness.api.agui import build_history_router
from harness.api.auth_routes import Auth
from harness.api.settings import Settings
from harness.api.wiring import build


def create_app(settings: Settings) -> FastAPI:
    sessions = UserSessions(settings.database_url)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncGenerator[None]:
        yield
        await sessions.dispose()

    wired = build(settings.database_url)
    auth = Auth(
        sessions,
        PgThreadOwners(Database(settings.database_url)),
        settings.jwt_secret.get_secret_value(),
    )
    app = FastAPI(lifespan=lifespan)
    app.include_router(auth.router())
    app.include_router(
        build_history_router(
            wired.steps, wired.runs, wired.tool_calls, wired.artifacts, auth.current_user_id
        )
    )
    return app


def create_app_from_env() -> FastAPI:
    """Factory entry for uvicorn: reads settings from the process environment."""
    return create_app(Settings.from_env(os.environ))
