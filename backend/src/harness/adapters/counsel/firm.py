"""Mock patent firm: accepts a packet with a send key, one delivery per key.

Implements DeliveryPort. Fault switches let tests lose the reply or deliver twice.
"""

from __future__ import annotations

import asyncio

from harness.domain.errors import ToolTimeout
from harness.domain.results import DeliveryReceipt, DeliveryRequest
from harness.ports import Clock, IdFactory


class FirmFaults:
    """duplicate_delivery: the request arrives twice. late_commit: the firm records the delivery
    but the reply is lost (the caller sees a timeout; `query` still finds it)."""

    def __init__(self, duplicate_delivery: bool = False, late_commit: bool = False) -> None:
        self.duplicate_delivery = duplicate_delivery
        self.late_commit = late_commit


class MockCounselFirm:
    def __init__(self, clock: Clock, ids: IdFactory, faults: FirmFaults | None = None) -> None:
        self._clock = clock
        self._ids = ids
        self.faults = faults or FirmFaults()
        self._lock = asyncio.Lock()
        self._receipts: dict[str, DeliveryReceipt] = {}
        self._requests: dict[str, DeliveryRequest] = {}

    async def send(self, request: DeliveryRequest) -> DeliveryReceipt:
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
        """How many deliveries the firm holds (tests assert one per key)."""
        return len(self._receipts)

    def request_for(self, key: str) -> DeliveryRequest | None:
        return self._requests.get(key)

    async def _accept(self, request: DeliveryRequest) -> DeliveryReceipt:
        async with self._lock:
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
