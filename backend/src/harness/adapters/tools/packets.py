"""packets.build: collect the latest forms of one candidate into a versioned packet.

Readiness is computed from field states, never taken from the caller.
"""

from __future__ import annotations

import json

from harness.adapters.tools.base import ToolHandler
from harness.adapters.tools.forms import FORM_KIND, field_statuses
from harness.adapters.tools.world import FixtureWorld
from harness.adapters.tools.write_tools import artifact_id_for, save_version
from harness.domain.context import StepContext
from harness.domain.errors import ToolFailure
from harness.domain.tools import ArtifactRefOut, PacketIn
from harness.domain.types import FieldStatus, Readiness, VersionRef
from harness.ports import ArtifactStore, Clock

PACKET_KIND = "counsel_packet"
FORM_TEMPLATES = ("disclosure_form", "filing_worksheet")


def readiness_of(statuses: list[str]) -> Readiness:
    if FieldStatus.MISSING.value in statuses:
        return Readiness.DRAFT
    if FieldStatus.NEEDS_COUNSEL.value in statuses:
        return Readiness.NEEDS_COUNSEL
    return Readiness.READY


class PacketsBuild(ToolHandler[PacketIn, ArtifactRefOut]):
    name = "packets.build"

    def __init__(self, world: FixtureWorld, store: ArtifactStore, clock: Clock) -> None:
        self._world = world
        self._store = store
        self._clock = clock

    async def handle(self, ctx: StepContext, args: PacketIn) -> ArtifactRefOut:
        forms: list[dict[str, object]] = []
        inputs: list[VersionRef] = []
        every_status: list[str] = []
        for template in FORM_TEMPLATES:
            form = f"{template}:{args.candidate}"
            row = await self._store.get(ctx.user_id, artifact_id_for(ctx, FORM_KIND, form))
            if row is None:
                raise ToolFailure(f"form {form} has not been filled")
            statuses = field_statuses(self._world, form, json.loads(row.content)["fields"])
            every_status += list(statuses.values())
            inputs.append(VersionRef(id=row.artifact_id, version=row.version))
            forms.append({"form": form, "ref": str(inputs[-1]), "fields": statuses})
        inputs.append(VersionRef(id=args.candidate, version=1))  # lineage: the invention itself
        content = json.dumps(
            {
                "candidate": args.candidate,
                "forms": forms,
                "readiness": readiness_of(every_status).value,
            },
            sort_keys=True,
        )
        return await save_version(
            self._store,
            self._clock,
            ctx,
            artifact_id_for(ctx, PACKET_KIND, args.candidate),
            PACKET_KIND,
            content,
            inputs,
        )
