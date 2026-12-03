"""WP08 acceptance tests: the mock patent firm, in memory and over Postgres."""

from __future__ import annotations

import asyncio

import pytest

from harness.adapters.counsel import FirmFaults, MockCounselFirm, PostgresCounselFirm
from harness.adapters.memory import SystemClock, UuidIds
from harness.adapters.postgres import Database
from harness.domain.errors import ToolFailure, ToolTimeout
from harness.domain.results import DeliveryRequest
from harness.domain.types import VersionRef


def req(packet: str = "pkt", version: int = 1, key: str | None = None) -> DeliveryRequest:
    ref = VersionRef(id=packet, version=version)
    return DeliveryRequest(key=key or str(ref), recipient="firm", packet=ref, body="b")


async def test_repeated_send_returns_the_earlier_delivery() -> None:
    f = MockCounselFirm(SystemClock(), UuidIds())
    first, second = await f.send(req()), await f.send(req())
    assert first == second and f.delivery_count() == 1 and f.attempt_count("pkt@1") == 2
    assert await f.query("pkt@1") == first
    assert await f.query("nope") is None


async def test_send_key_must_be_packet_at_version() -> None:
    f = MockCounselFirm(SystemClock(), UuidIds())
    await f.send(req(version=1))
    with pytest.raises(ToolFailure):
        await f.send(req(version=2, key="pkt@1"))
    assert f.delivery_count() == 1


async def test_late_commit_loses_the_reply_but_not_the_delivery() -> None:
    f = MockCounselFirm(SystemClock(), UuidIds(), FirmFaults(late_commit=True))
    with pytest.raises(ToolTimeout):
        await f.send(req())
    assert await f.query("pkt@1") is not None
    f.faults.late_commit = False
    assert await f.send(req()) == await f.query("pkt@1") and f.delivery_count() == 1


def pg_firm(url: str, faults: FirmFaults | None = None) -> PostgresCounselFirm:
    return PostgresCounselFirm(Database(url), SystemClock(), UuidIds(), faults)


@pytest.mark.db
async def test_concurrent_sends_record_one_delivery_per_key(database_url: str) -> None:
    # separate firm instances, each sending on its own connections: a real race
    firms = [pg_firm(database_url) for _ in range(5)]
    sends = [firms[i % 5].send(req("race")) for i in range(25)]
    receipts = await asyncio.gather(*sends, firms[0].send(req("other")))
    assert len({r.delivery_id for r in receipts[:25]}) == 1
    assert await firms[0].attempt_count("race@1") == 25  # all arrived
    assert await firms[0].stored_count("race@1") == 1  # one stored row, not just one id returned
    assert await firms[1].query("race@1") == receipts[0]
    assert await firms[0].query("other@1") == receipts[25]


@pytest.mark.db
async def test_new_firm_instance_still_returns_the_earlier_delivery(database_url: str) -> None:
    first = await pg_firm(database_url).send(req("restart"))
    after_restart = pg_firm(database_url)  # a new object on the same database
    assert await after_restart.query("restart@1") == first
    assert await after_restart.send(req("restart")) == first
    assert await after_restart.attempt_count("restart@1") == 2


@pytest.mark.db
async def test_duplicate_delivery_fault_keeps_one_delivery(database_url: str) -> None:
    f = pg_firm(database_url, FirmFaults(duplicate_delivery=True))
    receipt = await f.send(req("dup"))
    assert await f.attempt_count("dup@1") == 2  # it really arrived twice
    assert await f.stored_count("dup@1") == 1
    assert await f.query("dup@1") == receipt


@pytest.mark.db
async def test_late_commit_then_query_settles(database_url: str) -> None:
    f = pg_firm(database_url, FirmFaults(late_commit=True))
    with pytest.raises(ToolTimeout):
        await f.send(req("late"))
    assert await pg_firm(database_url).query("late@1") is not None
    assert await pg_firm(database_url).query("never@1") is None
