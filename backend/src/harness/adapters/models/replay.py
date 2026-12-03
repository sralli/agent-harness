"""Replay store under recordings/, keyed by call key. A missing key raises ReplayMismatch."""

from __future__ import annotations

import json
import re
from pathlib import Path

from pydantic import BaseModel

from harness.domain.context import StepContext
from harness.domain.errors import HarnessError, ReplayMismatch
from harness.domain.keys import inputs_hash, model_call_key
from harness.domain.records import JsonObj
from harness.domain.results import ModelInputs
from harness.domain.types import Purpose
from harness.ports import ModelPort

_KEY_LIKE = re.compile(
    r"""sk-[A-Za-z0-9_-]{20,}|(?i:api[_-]?key)["']?\s*[:=]\s*["'][A-Za-z0-9/+_-]{16,}["']"""
)


class UnsafeRecording(HarnessError):
    """A recording looked like it held a secret, so it was not written."""


class RecordingStore:
    """One JSON file per call key. Holds the answer and hashes, never the raw inputs."""

    def __init__(self, directory: Path) -> None:
        self._dir = directory

    def _path(self, key: str) -> Path:
        return self._dir / f"{key}.json"

    def read(self, key: str) -> JsonObj | None:
        path = self._path(key)
        if not path.exists():
            return None
        try:
            loaded: JsonObj = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ReplayMismatch(f"recording {key} is not valid JSON") from exc
        return loaded

    def write(self, key: str, entry: JsonObj) -> None:
        text = json.dumps(entry, indent=2, sort_keys=True)
        if _KEY_LIKE.search(text):
            raise UnsafeRecording(f"refusing to record {key}: content looks like a secret")
        self._dir.mkdir(parents=True, exist_ok=True)
        self._path(key).write_text(text + "\n", encoding="utf-8")


class ReplayModel:
    def __init__(self, store: RecordingStore) -> None:
        self._store = store

    async def decide[T: BaseModel](
        self, purpose: Purpose, inputs: ModelInputs, schema: type[T], ctx: StepContext
    ) -> T:
        key = model_call_key(ctx, purpose, inputs)
        entry = self._store.read(key)
        if entry is None:
            raise ReplayMismatch(
                f"no recording for {purpose.value} at step {ctx.step_id} "
                f"attempt {ctx.attempt} inputs {inputs_hash(inputs)[:12]}"
            )
        if "output" not in entry:
            raise ReplayMismatch(f"recording {key} has no output")
        return schema.model_validate(entry["output"])


class RecordingModel:
    """Wraps a live port and writes each answer to the store (`--record`)."""

    def __init__(self, inner: ModelPort, store: RecordingStore) -> None:
        self._inner = inner
        self._store = store

    async def decide[T: BaseModel](
        self, purpose: Purpose, inputs: ModelInputs, schema: type[T], ctx: StepContext
    ) -> T:
        answer = await self._inner.decide(purpose, inputs, schema, ctx)
        key = model_call_key(ctx, purpose, inputs)
        self._store.write(
            key,
            {
                "call_key": key,
                "purpose": purpose.value,
                "inputs_hash": inputs_hash(inputs),
                "output": answer.model_dump(mode="json"),
            },
        )
        return answer
