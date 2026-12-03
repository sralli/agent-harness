"""GET /runs/{id}/history body: step rows plus the run's tool calls, artifacts and model mode."""

from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, JsonValue

from harness.api.agui.mapping import step_view
from harness.domain.types import ArtifactStatus, Unknown, VersionRef
from harness.ports import ArtifactStore, RunStore, StepStore, ToolCallLog

MODE_UNKNOWN = Unknown(reason="the model mode is not recorded per run")
EXECUTION_MODE_UNKNOWN = Unknown(reason="the run record has no execution mode")


class ToolCallView(BaseModel):
    call_key: str
    tool: str


class ArtifactView(BaseModel):
    artifact_id: str
    version: int
    kind: str
    content: str
    status: ArtifactStatus
    stale_reason: str | None


class RunHistory(BaseModel):
    run_id: str
    steps: dict[str, dict[str, JsonValue]]
    tool_calls: list[ToolCallView]
    artifacts: list[ArtifactView]
    mode: str | Unknown
    execution_mode: str | Unknown  # code or tools: how this run did its work
    # `recovery` is left out until boot recovery (WP21) exists; the tracker shows Unknown.


class RunHistoryReader:
    """Reads one run's history from ports. Every read takes `user_id`."""

    def __init__(
        self,
        steps: StepStore,
        tool_calls: ToolCallLog,
        artifacts: ArtifactStore,
        runs: RunStore,
        mode: str | Unknown = MODE_UNKNOWN,
    ) -> None:
        self._mode = mode
        self._steps = steps
        self._runs = runs
        self._tool_calls = tool_calls
        self._artifacts = artifacts

    async def read_thread(self, user_id: UUID, run_ids: list[str], as_run: str) -> RunHistory:
        """One view over several runs, read only: no record is copied. Used for the run that
        carries a change command, so the tracker shows the thread's work as the change left it."""
        parts = [await self.read(user_id, r) for r in run_ids]
        seen: set[tuple[str, int]] = set()
        artifacts: list[ArtifactView] = []
        for part in parts:
            for a in part.artifacts:
                if (a.artifact_id, a.version) not in seen:
                    seen.add((a.artifact_id, a.version))
                    artifacts.append(a)
        return RunHistory(
            run_id=as_run,
            steps={k: v for p in parts for k, v in p.steps.items()},
            tool_calls=[c for p in parts for c in p.tool_calls],
            artifacts=artifacts,
            mode=self._mode,
            execution_mode=parts[0].execution_mode if parts else EXECUTION_MODE_UNKNOWN,
        )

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
                        content=record.content,
                        status=record.status,
                        stale_reason=record.stale_reason,
                    )
                )
        run = await self._runs.get(user_id, run_id)
        return RunHistory(
            run_id=run_id,
            steps={s.step_id: step_view(s) for s in rows},
            tool_calls=[ToolCallView(call_key=c.call_key, tool=c.tool) for c in calls],
            artifacts=artifacts,
            mode=self._mode,
            execution_mode=run.mode.value if run is not None else EXECUTION_MODE_UNKNOWN,
        )
