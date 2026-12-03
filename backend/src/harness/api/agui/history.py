"""GET /runs/{id}/history body: step rows plus the run's tool calls, artifacts and model mode."""

from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, JsonValue

from harness.api.agui.mapping import step_view
from harness.domain.types import ArtifactStatus, Unknown, VersionRef
from harness.ports import ArtifactStore, StepStore, ToolCallLog

MODE_UNKNOWN = Unknown(reason="the model mode is not recorded per run")


class ToolCallView(BaseModel):
    call_key: str
    tool: str


class ArtifactView(BaseModel):
    artifact_id: str
    version: int
    kind: str
    title: str | None  # None: no title is stored, the tracker shows Unknown
    content: str
    claims: list[JsonValue] | None  # None: artifacts do not store claims, shown as Unknown
    status: ArtifactStatus
    stale_reason: str | None


class RunHistory(BaseModel):
    run_id: str
    steps: dict[str, dict[str, JsonValue]]
    tool_calls: list[ToolCallView]
    artifacts: list[ArtifactView]
    mode: str | Unknown
    # `recovery` is left out until boot recovery (WP21) exists; the tracker shows Unknown.


class RunHistoryReader:
    """Reads one run's history from ports. Every read takes `user_id`."""

    def __init__(self, steps: StepStore, tool_calls: ToolCallLog, artifacts: ArtifactStore) -> None:
        self._steps = steps
        self._tool_calls = tool_calls
        self._artifacts = artifacts

    async def read(self, user_id: UUID, run_id: str) -> RunHistory:
        rows = await self._steps.list_for_run(user_id, run_id)
        calls = await self._tool_calls.list_for_run(user_id, run_id)
        seen: set[VersionRef] = set()
        artifacts: list[ArtifactView] = []
        for step in rows:  # a run's artifacts are the versions its steps list as outputs
            for ref in step.outputs:
                if ref in seen:
                    continue
                seen.add(ref)
                record = await self._artifacts.get(user_id, ref.id, ref.version)
                if record is None:
                    continue
                artifacts.append(
                    ArtifactView(
                        artifact_id=record.artifact_id,
                        version=record.version,
                        kind=record.kind,
                        title=None,
                        content=record.content,
                        claims=None,
                        status=record.status,
                        stale_reason=record.stale_reason,
                    )
                )
        return RunHistory(
            run_id=run_id,
            steps={s.step_id: step_view(s) for s in rows},
            tool_calls=[ToolCallView(call_key=c.call_key, tool=c.tool) for c in calls],
            artifacts=artifacts,
            mode=MODE_UNKNOWN,
        )
