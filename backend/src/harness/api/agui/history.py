"""GET /runs/{id}/history body: step rows plus the run's tool calls, artifacts and model mode."""

from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, Field, JsonValue

from harness.api.agui.artifact_view import ArtifactDescriber, ArtifactSummary
from harness.api.agui.mapping import step_view
from harness.api.capabilities import Capabilities
from harness.domain.errors import NotFound
from harness.domain.labels import call_outcome
from harness.domain.types import ToolOutcome, Unknown, VersionRef
from harness.ports import ArtifactStore, RunStore, StepStore, ToolCallLog

MODE_UNKNOWN = Unknown(reason="the model mode is not recorded per run")
RUN_STATUS_UNKNOWN = Unknown(reason="the run record is not stored")
EXECUTION_MODE_UNKNOWN = Unknown(reason="the run record has no execution mode")


class ToolCallView(BaseModel):
    call_key: str
    tool: str
    step_id: str
    args_summary: str
    args_hash: str  # the whole arguments, hashed: the same hash and tool is the same ask
    outcome: str  # ok, denied, failed or limit
    reason: str | None = None  # why a call was denied; empty for every other outcome


class ArtifactView(ArtifactSummary):
    content: str


class ArtifactDetail(ArtifactView):
    versions: list[int]  # every saved version of this artifact, oldest first


class RunHistory(BaseModel):
    run_id: str
    steps: dict[str, dict[str, JsonValue]]
    tool_calls: list[ToolCallView]
    artifacts: list[ArtifactView]
    mode: str | Unknown
    execution_mode: str | Unknown  # code or tools: how this run did its work
    run_status: str | Unknown = RUN_STATUS_UNKNOWN  # "stopped" when the person ended the run
    phase_order: list[str] = Field(default_factory=lambda: [])  # manifest order of the phases
    # There is no `recovery` field: boot recovery runs at app startup (`api/boot.py`) and its
    # effects are in the stores (the send ledger, the status of a run), which this view reads.


class RunHistoryReader:
    """Reads one run's history from ports. Every read takes `user_id`."""

    def __init__(
        self,
        steps: StepStore,
        tool_calls: ToolCallLog,
        artifacts: ArtifactStore,
        runs: RunStore,
        mode: str | Unknown = MODE_UNKNOWN,
        capabilities: Capabilities | None = None,
    ) -> None:
        self._capabilities = capabilities
        self._mode = mode
        self._steps = steps
        self._runs = runs
        self._tool_calls = tool_calls
        self._artifacts = artifacts
        self._describer = ArtifactDescriber(artifacts)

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
            phase_order=self.phase_order(
                list(dict.fromkeys(str(v["agent"]) for p in parts for v in p.steps.values()))
            ),
        )

    def phase_order(self, agents: list[str]) -> list[str]:
        return self._capabilities.phase_order(agents) if self._capabilities is not None else list()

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
                summary = await self._describer.describe(user_id, record)
                artifacts.append(ArtifactView(**summary.model_dump(), content=record.content))
        run = await self._runs.get(user_id, run_id)
        return RunHistory(
            run_id=run_id,
            steps={s.step_id: step_view(s) for s in rows},
            tool_calls=[
                ToolCallView(
                    call_key=c.call_key,
                    tool=c.tool,
                    step_id=c.step_id,
                    args_summary=c.args_summary,
                    args_hash=c.args_hash,
                    outcome=call_outcome(c.outcome),
                    reason=c.error if c.outcome is ToolOutcome.DENIED else None,
                )
                for c in calls
            ],
            artifacts=artifacts,
            mode=self._mode,
            execution_mode=run.mode.value if run is not None else EXECUTION_MODE_UNKNOWN,
            run_status=run.status.value if run is not None else RUN_STATUS_UNKNOWN,
            phase_order=self.phase_order(list(dict.fromkeys(s.agent for s in rows))),
        )


class ArtifactReader:
    """Reads one artifact version with its content and the list of its versions. Always per user."""

    def __init__(self, artifacts: ArtifactStore) -> None:
        self._artifacts = artifacts
        self._describer = ArtifactDescriber(artifacts)

    async def read(self, user_id: UUID, artifact_id: str, version: int | None) -> ArtifactDetail:
        record = await self._artifacts.get(user_id, artifact_id, version)
        if record is None:
            raise NotFound(f"artifact {artifact_id}")
        versions = sorted(
            r.version
            for r in await self._artifacts.list_for_user(user_id)
            if r.artifact_id == artifact_id
        )
        summary = await self._describer.describe(user_id, record)
        return ArtifactDetail(**summary.model_dump(), content=record.content, versions=versions)
