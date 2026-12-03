"""Mock patent firm: accepts a packet with a send key, one delivery per key.

Implements DeliveryPort. Fault switches let tests lose the reply or deliver twice.
"""

from __future__ import annotations

import asyncio

from harness.domain.errors import ToolFailure, ToolTimeout
from harness.domain.results import DeliveryReceipt, DeliveryRequest
from harness.ports import Clock, IdFactory


class FirmFaults:
    """duplicate_delivery: the request arrives twice. late_commit: the firm records the delivery
    but the reply is lost (the caller sees a timeout; `query` still finds it)."""

    def __init__(self, duplicate_delivery: bool = False, late_commit: bool = False) -> None:
        self.duplicate_delivery = duplicate_delivery
        self.late_commit = late_commit


def check_send_key(request: DeliveryRequest) -> None:
    """The send key is `packet_id@version` (architecture 7). Anything else is refused, so a key
    can never return the receipt of a different packet version."""
    expected = f"{request.packet.id}@{request.packet.version}"
    if request.key != expected:
        raise ToolFailure(f"send key {request.key!r} does not match the packet {expected!r}")


class MockCounselFirm:
    """In-memory firm for fast tests. It forgets everything on restart: use PostgresCounselFirm
    where a restart matters."""

    def __init__(self, clock: Clock, ids: IdFactory, faults: FirmFaults | None = None) -> None:
        self._clock = clock
        self._ids = ids
        self.faults = faults or FirmFaults()
        self._lock = asyncio.Lock()
        self._receipts: dict[str, DeliveryReceipt] = {}
        self._requests: dict[str, DeliveryRequest] = {}
        self._attempts: list[str] = []

    async def send(self, request: DeliveryRequest) -> DeliveryReceipt:
        check_send_key(request)
        receipt = await self._accept(request)
        if self.faults.duplicate_delivery:
            await self._accept(request)
        if self.faults.late_commit:
            raise ToolTimeout(f"reply lost for send key {request.key}")
        return receipt

    async def query(self, key: str) -> DeliveryReceipt | None:
        async with self._lock:
            return self._receipts.get(key)

    def delivery_count(self) -> int:
        """Deliveries held. One per send key."""
        return len(self._receipts)

    def attempt_count(self, key: str) -> int:
        """Requests received for this key, including repeats (append-only)."""
        return self._attempts.count(key)

    def request_for(self, key: str) -> DeliveryRequest | None:
        return self._requests.get(key)

    async def _accept(self, request: DeliveryRequest) -> DeliveryReceipt:
        async with self._lock:
            self._attempts.append(request.key)
            earlier = self._receipts.get(request.key)
            if earlier is not None:
                return earlier
            receipt = DeliveryReceipt(
                key=request.key,
                delivery_id=self._ids.new_id("dlv"),
                received_at=self._clock.now(),
            )
            self._receipts[request.key] = receipt
            self._requests[request.key] = request
            return receipt
