"""WP08 acceptance tests: the mock patent firm."""

from __future__ import annotations

import asyncio

import pytest

from harness.adapters.counsel import FirmFaults, MockCounselFirm
from harness.adapters.memory import SystemClock, UuidIds
from harness.domain.errors import ToolTimeout
from harness.domain.results import DeliveryRequest
from harness.domain.types import VersionRef


def req(key: str = "pkt@1") -> DeliveryRequest:
    return DeliveryRequest(
        key=key, recipient="firm", packet=VersionRef(id="pkt", version=1), body="b"
    )


def firm(faults: FirmFaults | None = None) -> MockCounselFirm:
    return MockCounselFirm(SystemClock(), UuidIds(), faults)


async def test_repeated_send_returns_the_earlier_delivery() -> None:
    f = firm()
    first, second = await f.send(req()), await f.send(req())
    assert first == second and f.delivery_count() == 1
    assert await f.query("pkt@1") == first
    assert await f.query("nope") is None


async def test_concurrent_sends_record_one_delivery_per_key() -> None:
    f = firm()
    receipts = await asyncio.gather(*[f.send(req("a@1")) for _ in range(20)], f.send(req("b@1")))
    assert len({r.delivery_id for r in receipts[:20]}) == 1
    assert f.delivery_count() == 2


async def test_duplicate_delivery_fault_still_one_record() -> None:
    f = firm(FirmFaults(duplicate_delivery=True))
    await f.send(req())
    assert f.delivery_count() == 1


async def test_late_commit_loses_the_reply_but_not_the_delivery() -> None:
    f = firm(FirmFaults(late_commit=True))
    with pytest.raises(ToolTimeout):
        await f.send(req())
    assert await f.query("pkt@1") is not None
    f.faults.late_commit = False
    again = await f.send(req())
    assert again == await f.query("pkt@1") and f.delivery_count() == 1
