"""Mock patent firm backed by Postgres, so it survives a restart. Each call opens its own
connection; the primary key on `send_key` is what makes concurrent sends safe."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from harness.adapters.counsel.firm import FirmFaults, check_send_key
from harness.adapters.postgres import Database
from harness.domain.errors import ToolFailure, ToolTimeout
from harness.domain.results import DeliveryReceipt, DeliveryRequest
from harness.ports import Clock, IdFactory


def _receipt(row: dict[str, Any]) -> DeliveryReceipt:  # Any: a psycopg dict row
    received: datetime = row["received_at"]
    return DeliveryReceipt(
        key=row["send_key"], delivery_id=row["delivery_id"], received_at=received
    )


class PostgresCounselFirm:
    def __init__(
        self, db: Database, clock: Clock, ids: IdFactory, faults: FirmFaults | None = None
    ) -> None:
        self._db = db
        self._clock = clock
        self._ids = ids
        self.faults = faults or FirmFaults()

    async def send(self, request: DeliveryRequest) -> DeliveryReceipt:
        check_send_key(request)
        receipt = await self._accept(request)
        if self.faults.duplicate_delivery:
            await self._accept(request)
        if self.faults.late_commit:
            raise ToolTimeout(f"reply lost for send key {request.key}")
        return receipt

    async def query(self, key: str) -> DeliveryReceipt | None:
        async with await self._db.connect() as conn:
            cur = await conn.execute("SELECT * FROM firm_deliveries WHERE send_key = %s", (key,))
            row = await cur.fetchone()
        return None if row is None else _receipt(row)

    async def delivery_count(self) -> int:
        async with await self._db.connect() as conn:
            cur = await conn.execute("SELECT count(*) AS n FROM firm_deliveries")
            row = await cur.fetchone()
        return 0 if row is None else int(row["n"])

    async def stored_count(self, key: str) -> int:
        """Rows stored for this send key. Must be 1 after any number of sends."""
        async with await self._db.connect() as conn:
            cur = await conn.execute(
                "SELECT count(*) AS n FROM firm_deliveries WHERE send_key = %s", (key,)
            )
            row = await cur.fetchone()
        return 0 if row is None else int(row["n"])

    async def attempt_count(self, key: str) -> int:
        async with await self._db.connect() as conn:
            cur = await conn.execute(
                "SELECT count(*) AS n FROM firm_attempts WHERE send_key = %s", (key,)
            )
            row = await cur.fetchone()
        return 0 if row is None else int(row["n"])

    async def _accept(self, request: DeliveryRequest) -> DeliveryReceipt:
        now = self._clock.now()
        async with await self._db.connect() as conn:
            await conn.execute(
                "INSERT INTO firm_attempts (send_key, attempted_at) VALUES (%s, %s)",
                (request.key, now),
            )
            await conn.execute(
                "INSERT INTO firm_deliveries (send_key, delivery_id, recipient, packet_id,"
                " packet_version, body, received_at) VALUES (%s, %s, %s, %s, %s, %s, %s)"
                " ON CONFLICT (send_key) DO NOTHING",
                (
                    request.key,
                    self._ids.new_id("dlv"),
                    request.recipient,
                    request.packet.id,
                    request.packet.version,
                    request.body,
                    now,
                ),
            )
            cur = await conn.execute(
                "SELECT * FROM firm_deliveries WHERE send_key = %s", (request.key,)
            )
            row = await cur.fetchone()
        if row is None:  # cannot happen: the insert or an earlier one stored it
            raise ToolFailure(f"firm lost the delivery for {request.key}")
        return _receipt(row)
