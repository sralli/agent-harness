"""Saves every code run to code_runs, whatever the inner sandbox is."""

from __future__ import annotations

from pathlib import Path

from harness.domain.context import StepContext
from harness.domain.records import CodeRunRecord
from harness.domain.results import CodeRunResult, Limits
from harness.ports import Clock, CodeRunStore, SandboxPort


class RecordingSandbox:
    """Decorates a SandboxPort: runs the code, then stores code, hash, calls, result, error."""

    def __init__(self, inner: SandboxPort, store: CodeRunStore, clock: Clock) -> None:
        self._inner = inner
        self._store = store
        self._clock = clock

    async def run(
        self,
        ctx: StepContext,
        code: str,
        sdk_modules: list[str],
        limits: Limits,
        allowed_tools: tuple[str, ...],
        skill_scripts_dir: Path | None = None,
    ) -> CodeRunResult:
        out = await self._inner.run(
            ctx, code, sdk_modules, limits, allowed_tools, skill_scripts_dir
        )
        await self._store.save(
            CodeRunRecord(
                code_hash=out.code_hash,
                step_id=ctx.step_id,
                run_id=ctx.run_id,
                user_id=ctx.user_id,
                code=code,
                status=out.status,
                calls=[c.model_dump(mode="json") for c in out.calls],
                result=out.result,
                error=out.error,
                created_at=self._clock.now(),
            )
        )
        return out

    async def close_run(self, run_id: str) -> None:
        await self._inner.close_run(run_id)

    async def cleanup_orphans(self) -> int:
        return await self._inner.cleanup_orphans()
