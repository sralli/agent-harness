"""The app factory: settings, auth routes and the run-history guard."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator

import psycopg
import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr

from harness.api.app import create_app
from harness.api.settings import Settings
from harness.domain.errors import MissingSetting


def test_settings_fail_without_the_secret() -> None:
    with pytest.raises(MissingSetting, match="HARNESS_JWT_SECRET"):
        Settings.from_env({"HARNESS_DATABASE_URL": "postgresql://localhost/x"})


def test_settings_reject_a_short_secret() -> None:
    with pytest.raises(MissingSetting, match="at least 32 bytes"):
        Settings.from_env(
            {"HARNESS_JWT_SECRET": "short", "HARNESS_DATABASE_URL": "postgresql://localhost/x"}
        )


def test_settings_fail_without_the_database_url() -> None:
    with pytest.raises(MissingSetting, match="HARNESS_DATABASE_URL"):
        Settings.from_env({"HARNESS_JWT_SECRET": uuid.uuid4().hex})


def test_settings_read_the_environment() -> None:
    secret = uuid.uuid4().hex
    settings = Settings.from_env(
        {"HARNESS_JWT_SECRET": secret, "HARNESS_DATABASE_URL": "postgresql://localhost/x"}
    )
    assert settings.jwt_secret.get_secret_value() == secret
    assert secret not in repr(settings)


@pytest.fixture
async def client(database_url: str) -> AsyncIterator[AsyncClient]:
    settings = Settings(jwt_secret=SecretStr(uuid.uuid4().hex * 2), database_url=database_url)
    app: FastAPI = create_app(settings)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


async def _token(client: AsyncClient) -> str:
    email, password = f"u-{uuid.uuid4().hex[:8]}@example.com", "pw-" + uuid.uuid4().hex
    r = await client.post("/auth/register", json={"email": email, "password": password})
    assert r.status_code == 201, r.text
    r = await client.post("/auth/login", data={"username": email, "password": password})
    assert r.status_code == 200, r.text
    return str(r.json()["access_token"])


@pytest.mark.db
async def test_register_then_login_returns_a_token(client: AsyncClient) -> None:
    assert await _token(client)


@pytest.mark.db
async def test_history_needs_a_token(client: AsyncClient) -> None:
    assert (await client.get("/runs/some-run/history")).status_code == 401


@pytest.mark.db
async def test_history_of_an_unknown_run_is_404(client: AsyncClient) -> None:
    headers = {"Authorization": f"Bearer {await _token(client)}"}
    assert (await client.get("/runs/no-such-run/history", headers=headers)).status_code == 404


@pytest.mark.db
async def test_history_of_another_users_run_is_404(client: AsyncClient, database_url: str) -> None:
    run_id = f"run-{uuid.uuid4().hex[:8]}"
    with psycopg.connect(database_url, autocommit=True) as conn:
        conn.execute(
            "INSERT INTO runs (run_id, thread_id, user_id, agent, status, created_at, updated_at)"
            " VALUES (%s, 't', %s, 'research', 'done', now(), now())",
            (run_id, uuid.uuid4()),
        )
    headers = {"Authorization": f"Bearer {await _token(client)}"}
    assert (await client.get(f"/runs/{run_id}/history", headers=headers)).status_code == 404
