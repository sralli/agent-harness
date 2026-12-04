"""What the post-selection steps saved, read from the artifact store and never from a step's
`finish` text. Model-written code may end with prose; the forms, packets and requests it saved
are still there, by kind and candidate."""

from __future__ import annotations

import json
from typing import Any, cast
from uuid import UUID

from harness.domain.types import VersionRef
from harness.ports import ArtifactStore

type Json = dict[str, Any]  # Any: artifact content is JSON

FORM_KIND = "form"
PACKET_KIND = "counsel_packet"
REQUEST_KIND = "handoff-request"


def _object(content: str) -> Json | None:
    """The artifact body when it is a JSON object; a model may save anything under a kind."""
    try:
        body: object = json.loads(content)
    except ValueError:
        return None
    return cast(Json, body) if isinstance(body, dict) else None


class HandoffRecords:
    def __init__(self, artifacts: ArtifactStore) -> None:
        self._artifacts = artifacts

    async def forms(self, user_id: UUID, candidates: list[str]) -> dict[str, list[str]]:
        """Form artifact ids by candidate (the part after the colon in the form name), for the
        candidates that have at least one form saved."""
        found: dict[str, dict[str, None]] = {}
        for row in await self._artifacts.list_for_user(user_id):
            body = _object(row.content) if row.kind == FORM_KIND else None
            name = str(body.get("form", "")) if body else ""
            who = name.partition(":")[2]
            if who in candidates:
                found.setdefault(who, {})[row.artifact_id] = None
        return {who: sorted(found[who]) for who in candidates if who in found}

    async def packets(self, user_id: UUID, saved: list[VersionRef]) -> list[Json]:
        """`{candidate, packet_id, version, readiness}` for each counsel packet among `saved`
        (the step's saved artifacts); the newest version of a candidate's packet wins."""
        newest: dict[str, Json] = {}
        for ref in saved:
            row = await self._artifacts.get(user_id, ref.id, ref.version)
            body = _object(row.content) if row is not None and row.kind == PACKET_KIND else None
            if body is None or not {"candidate", "readiness"} <= body.keys():
                continue
            who = str(body["candidate"])
            if who not in newest or ref.version >= newest[who]["version"]:
                newest[who] = {
                    "candidate": who,
                    "packet_id": ref.id,
                    "version": ref.version,
                    "readiness": str(body["readiness"]),
                }
        return [newest[who] for who in sorted(newest)]

    async def requests(self, user_id: UUID, saved: list[VersionRef]) -> list[Json]:
        """The rows of the `handoff-request` artifact among `saved`: candidate, packet, status."""
        for ref in reversed(saved):
            row = await self._artifacts.get(user_id, ref.id, ref.version)
            if row is not None and row.kind == REQUEST_KIND:
                rows: object = json.loads(row.content)
                found = cast(list[object], rows) if isinstance(rows, list) else []
                return [cast(Json, r) for r in found if isinstance(r, dict)]
        return []
