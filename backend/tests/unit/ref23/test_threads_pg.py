"""REF23 on the real app and Postgres: two people each see only their own chats."""

from __future__ import annotations

import json
import uuid
from collections.abc import AsyncIterator
from typing import Any

import psycopg
import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr

from harness.api.app import create_app
from harness.api.settings import Settings
from harness.api.wiring import build_chat

pytestmark = pytest.mark.db


@pytest.fixture
async def client(database_url: str) -> AsyncIterator[AsyncClient]:
    settings = Settings(jwt_secret=SecretStr(uuid.uuid4().hex * 2), database_url=database_url)
    app = create_app(settings, {}, build_chat("fake", {}))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


async def sign_up(client: AsyncClient) -> dict[str, str]:
    email, password = f"u-{uuid.uuid4().hex[:8]}@example.com", "pw-" + uuid.uuid4().hex
    assert (
        await client.post("/auth/register", json={"email": email, "password": password})
    ).status_code == 201
    r = await client.post("/auth/login", data={"username": email, "password": password})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


async def say(
    client: AsyncClient, who: dict[str, str], thread: str, text: str
) -> list[dict[str, Any]]:
    message = {"id": "u1", "role": "user", "content": text}
    body = {"threadId": thread, "runId": "c", "state": {}, "tools": [], "context": [],
            "forwardedProps": {}, "messages": [message]}  # fmt: skip
    r = await client.post("/agui", json=body, headers={**who, "accept": "text/event-stream"})
    assert r.status_code == 200, r.text
    return [json.loads(x[6:]) for x in r.text.splitlines() if x.startswith("data: ")]


async def test_two_people_see_only_their_own_chats(client: AsyncClient) -> None:
    alice, bob = await sign_up(client), await sign_up(client)
    mine = (await client.post("/threads", headers=alice)).json()["id"]
    await say(client, alice, mine, "Research who solves room occupancy sensing.")
    await say(client, bob, "bob-thread", "hmm")
    a = (await client.get("/threads", headers=alice)).json()
    b = (await client.get("/threads", headers=bob)).json()
    assert [t["id"] for t in a] == [mine] and [t["id"] for t in b] == ["bob-thread"]
    assert a[0]["title"] == "Research who solves room occupancy sensing."
    for call in (
        client.get(f"/threads/{mine}/messages", headers=bob),
        client.patch(f"/threads/{mine}", json={"title": "x"}, headers=bob),
        client.delete(f"/threads/{mine}", headers=bob),
    ):
        assert (await call).status_code == 404
    assert (await client.get("/threads")).status_code == 401  # signed in only
    assert (await client.delete(f"/threads/{mine}", headers=alice)).status_code == 204
    assert (await client.get("/threads", headers=alice)).json() == []
    assert [t["id"] for t in (await client.get("/threads", headers=bob)).json()] == ["bob-thread"]


async def test_a_deleted_thread_keeps_its_rows(client: AsyncClient, database_url: str) -> None:
    alice = await sign_up(client)
    events = await say(client, alice, "kept", "Research who solves room occupancy sensing.")
    run_id = events[0]["runId"]
    await client.delete("/threads/kept", headers=alice)
    with psycopg.connect(database_url) as conn:
        row = conn.execute("SELECT deleted_at FROM sessions WHERE thread_id = 'kept'").fetchone()
        turns = conn.execute(
            "SELECT count(*) FROM thread_turns WHERE thread_id = 'kept'"
        ).fetchone()
    assert row is not None and row[0] is not None
    assert turns == (1,)  # runs live in the in-memory chat stack of this test
    assert (await client.get(f"/runs/{run_id}/history", headers=alice)).status_code == 200


async def test_me_names_the_signed_in_person(client: AsyncClient) -> None:
    who = await sign_up(client)
    me = (await client.get("/auth/me", headers=who)).json()
    assert me["email"].endswith("@example.com")
    assert (await client.get("/auth/me")).status_code == 401
