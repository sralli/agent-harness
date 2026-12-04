"""What the chat and tracker know about a saved artifact: a name, a detail line and its inputs."""

from __future__ import annotations

from uuid import UUID

from ag_ui.core import CustomEvent
from pydantic import BaseModel

from harness.domain.labels import FieldCounts, artifact_label
from harness.domain.records import ArtifactRecord, StepRecord
from harness.domain.types import ArtifactStatus, EntityRef
from harness.ports import ArtifactStore


class MadeFrom(BaseModel):
    id: str
    version: int
    name: str


class ArtifactSummary(BaseModel):
    artifact_id: str
    version: int
    kind: str
    name: str
    detail: str
    status: ArtifactStatus
    stale_reason: str | None
    made_from: list[MadeFrom]
    field_counts: FieldCounts | None


class ArtifactDescriber:
    """Builds the summary for a stored artifact; names its inputs from the same label map."""

    def __init__(self, artifacts: ArtifactStore) -> None:
        self._artifacts = artifacts

    async def describe(self, user_id: UUID, record: ArtifactRecord) -> ArtifactSummary:
        label = artifact_label(record.kind, record.content)
        made_from: list[MadeFrom] = []
        for ref in record.inputs:
            if isinstance(ref, EntityRef):
                continue  # an invention or fixture id has no version here
            source = await self._artifacts.get(user_id, ref.id, ref.version)
            if source is not None:
                name = artifact_label(source.kind, source.content).name
                made_from.append(MadeFrom(id=ref.id, version=ref.version, name=name))
        return ArtifactSummary(
            artifact_id=record.artifact_id,
            version=record.version,
            kind=record.kind,
            name=label.name,
            detail=label.detail,
            status=record.status,
            stale_reason=record.stale_reason,
            made_from=made_from,
            field_counts=label.field_counts,
        )


class ArtifactAnnouncer:
    """Announces each output a step lists, once per stream, with its name and detail."""

    def __init__(self, artifacts: ArtifactStore) -> None:
        self._artifacts = artifacts
        self._describer = ArtifactDescriber(artifacts)

    async def announce(
        self,
        user_id: UUID,
        run_id: str,
        before: list[StepRecord],
        after: list[StepRecord],
        announced: set[tuple[str, int]],
    ) -> list[CustomEvent]:
        old = {(ref.id, ref.version) for step in before for ref in step.outputs}
        events: list[CustomEvent] = []
        for step in after:
            for ref in step.outputs:
                key = (ref.id, ref.version)
                if key in old or key in announced:
                    continue
                announced.add(key)
                record = await self._artifacts.get(user_id, ref.id, ref.version)
                if record is None:
                    continue
                summary = await self._describer.describe(user_id, record)
                value = {"run_id": run_id, **summary.model_dump(mode="json")}
                events.append(CustomEvent(name="artifact.saved", value=value))
        return events
