"""WP01 acceptance tests: sign-up, sign-in, ownership. Need Postgres (marked db)."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator, Callable

import psycopg
import pytest
from fastapi import Depends, FastAPI
from httpx import ASGITransport, AsyncClient
from tests.support import T0

from harness.adapters.auth.ownership import PgThreadOwners
from harness.adapters.auth.seed import DEMO_USERS, seed
from harness.adapters.auth.users import UserSessions
from harness.adapters.memory import (
    MemoryApprovalStore,
    MemoryArtifactStore,
    MemoryRunStore,
    MemoryStepStore,
)
from harness.adapters.postgres import Database
from harness.api.auth_routes import Auth, not_found
from harness.domain.records import ApprovalRecord, ArtifactRecord, RunRecord, StepRecord
from harness.domain.types import RunStatus, StepStatus

pytestmark = pytest.mark.db
SECRET = uuid.uuid4().hex + uuid.uuid4().hex  # random per run; never a fixed value


class World:
    def __init__(self, client: AsyncClient, url: str) -> None:
        self.client = client
        self.url = url
        self.artifacts = MemoryArtifactStore()
        self.approvals = MemoryApprovalStore()
        self.steps = MemoryStepStore()
        self.runs = MemoryRunStore()

    async def sign_up(self, name: str) -> tuple[uuid.UUID, dict[str, str]]:
        email, password = f"{name}-{uuid.uuid4().hex[:6]}@example.com", "pw-" + uuid.uuid4().hex
        r = await self.client.post("/auth/register", json={"email": email, "password": password})
        assert r.status_code == 201, r.text
        r = await self.client.post("/auth/login", data={"username": email, "password": password})
        assert r.status_code == 200, r.text
        return await self._id(email), {"Authorization": f"Bearer {r.json()['access_token']}"}

    def new_thread(self) -> str:
        return f"thread-{uuid.uuid4().hex[:8]}"

    async def _id(self, email: str) -> uuid.UUID:
        with psycopg.connect(self.url) as conn:
            row = conn.execute("SELECT id FROM users WHERE email = %s", (email,)).fetchone()
        assert row is not None
        return row[0]

    def own_thread(self, user: uuid.UUID, thread: str) -> None:
        with psycopg.connect(self.url, autocommit=True) as conn:
            conn.execute(
                "INSERT INTO sessions (thread_id, user_id, agent) VALUES (%s, %s, 'research')",
                (thread, user),
            )


@pytest.fixture
async def world(database_url: str) -> AsyncIterator[World]:
    sessions = UserSessions(database_url)
    auth = Auth(sessions, PgThreadOwners(Database(database_url)), SECRET)
    app = FastAPI()
    app.include_router(auth.router())
    w = World(AsyncClient(transport=ASGITransport(app=app), base_url="http://test"), database_url)

    @app.get("/threads/{thread_id}/runs", dependencies=[Depends(auth.require_owner)])  # noqa: B008
    async def thread(thread_id: str) -> dict[str, list[str]]:
        return {"runs": []}

    @app.get("/artifacts/{artifact_id}")
    async def artifact(
        artifact_id: str,
        user: uuid.UUID = Depends(auth.current_user_id),  # noqa: B008
    ) -> dict[str, str]:
        found = await w.artifacts.get(user, artifact_id)
        if found is None:
            raise not_found("artifact")
        return {"id": found.artifact_id}

    @app.get("/approvals/{approval_id}")
    async def approval(
        approval_id: str,
        user: uuid.UUID = Depends(auth.current_user_id),  # noqa: B008
    ) -> dict[str, str]:
        found = await w.approvals.get(user, approval_id)
        if found is None:
            raise not_found("approval")
        return {"id": found.approval_id}

    @app.get("/steps/{step_id}")
    async def step(
        step_id: str,
        user: uuid.UUID = Depends(auth.current_user_id),  # noqa: B008
    ) -> list[str]:
        history = await w.steps.history(user, step_id)
        if not history:
            raise not_found("step")
        return [h.step_id for h in history]

    async with w.client:
        yield w
    await sessions.dispose()


async def _seed_for(w: World, user: uuid.UUID, thread: str) -> None:
    w.own_thread(user, thread)
    await w.artifacts.save(
        ArtifactRecord(
            artifact_id="a1",
            version=1,
            kind="note",
            user_id=user,
            content="x",
            content_hash="h",
            created_at=T0,
        )
    )
    await w.runs.put(
        RunRecord(
            run_id="r",
            thread_id=thread,
            user_id=user,
            agent="research",
            status=RunStatus.DONE,
            created_at=T0,
            updated_at=T0,
        )
    )
    await w.approvals.put(
        ApprovalRecord(
            approval_id="p1",
            user_id=user,
            run_id="r",
            thread_id=thread,
            step_id="s",
            agent="research",
            tool="send",
            recipient="c",
            packet_id="k",
            packet_version=1,
            action={},
            fingerprint="f",
            requested_at=T0,
        )
    )
    await w.steps.append(
        StepRecord(
            step_id="s1",
            run_id="r",
            thread_id=thread,
            user_id=user,
            agent="research",
            phase="work",
            status=StepStatus.DONE,
            started_at=T0,
        )
    )


async def test_new_sign_up_sees_no_runs_artifacts_or_approvals(world: World) -> None:
    a, _ = await world.sign_up("a")
    thread = world.new_thread()
    await _seed_for(world, a, thread)
    fresh, h_new = await world.sign_up("fresh")
    assert fresh != a
    # the data exists for A ...
    assert await world.runs.list_for_thread(a, thread)
    assert await world.artifacts.list_for_user(a)
    assert await world.approvals.list_pending(a, None)
    # ... and the new user's own lists are empty
    assert await world.runs.list_for_thread(fresh, thread) == []
    assert await world.artifacts.list_for_user(fresh) == []
    assert await world.approvals.list_pending(fresh, None) == []
    for path in (f"/threads/{thread}/runs", "/artifacts/a1", "/approvals/p1", "/steps/s1"):
        assert (await world.client.get(path, headers=h_new)).status_code == 404


async def test_user_b_gets_404_for_user_a_thread_artifact_approval_and_step(world: World) -> None:
    a, h_a = await world.sign_up("a")
    _, h_b = await world.sign_up("b")
    thread = world.new_thread()
    await _seed_for(world, a, thread)
    paths = (f"/threads/{thread}/runs", "/artifacts/a1", "/approvals/p1", "/steps/s1")
    for path in paths:
        assert (await world.client.get(path, headers=h_a)).status_code == 200, path
        assert (await world.client.get(path, headers=h_b)).status_code == 404, path


@pytest.mark.parametrize(
    "tamper", [lambda t: None, lambda t: t[:-2] + ("AA" if t[-2:] != "AA" else "BB"), lambda t: "x"]
)
async def test_missing_or_tampered_token_gets_401(
    world: World, tamper: Callable[[str], str | None]
) -> None:
    a, h_a = await world.sign_up("a")
    thread = world.new_thread()
    await _seed_for(world, a, thread)
    token = h_a["Authorization"].removeprefix("Bearer ")
    bad = tamper(token)
    headers = {} if bad is None else {"Authorization": f"Bearer {bad}"}
    for path in (f"/threads/{thread}/runs", "/artifacts/a1", "/approvals/p1", "/steps/s1"):
        assert (await world.client.get(path, headers=headers)).status_code == 401, path


def _clear_demo_users(url: str) -> None:
    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute("DELETE FROM users WHERE email = ANY(%s)", (list(DEMO_USERS),))


async def test_seed_treats_empty_password_variable_as_unset(world: World) -> None:
    sessions = UserSessions(world.url)
    try:
        _clear_demo_users(world.url)
        made = await seed(
            sessions, {"HARNESS_FOUNDER_PASSWORD": "", "HARNESS_COLLEAGUE_PASSWORD": ""}
        )
    finally:
        await sessions.dispose()
    assert all(pw for pw in made.values())  # both generated, so both are printed
    r = await world.client.post(
        "/auth/login",
        data={"username": "founder@demo.local", "password": made["founder@demo.local"]},
    )
    assert r.status_code == 200


async def test_seed_creates_two_demo_users_once(world: World, database_url: str) -> None:
    _clear_demo_users(database_url)
    sessions = UserSessions(database_url)
    try:
        first = await seed(sessions, {"HARNESS_FOUNDER_PASSWORD": "from-env-pass"})
        again = await seed(sessions, {})
    finally:
        await sessions.dispose()
    assert first["founder@demo.local"] is None  # came from env, so nothing to print
    assert first["colleague@demo.local"] is not None  # generated, printed once
    assert again == {"founder@demo.local": None, "colleague@demo.local": None}
    r = await world.client.post(
        "/auth/login", data={"username": "founder@demo.local", "password": "from-env-pass"}
    )
    assert r.status_code == 200


async def test_thread_ownership_survives_a_restart(database_url: str) -> None:
    """A new owners object stands in for a restarted API: the first claim still holds."""
    alice, bob = uuid.uuid4(), uuid.uuid4()
    assert await PgThreadOwners(Database(database_url)).claim(alice, "t-restart")
    after_restart = PgThreadOwners(Database(database_url))
    assert await after_restart.claim(alice, "t-restart")
    assert not await after_restart.claim(bob, "t-restart")
    assert await after_restart.owner_of("t-restart") == alice
