"""Gates: pure functions each agent declares in `agents/<name>/phases.py` (architecture 5)."""

from __future__ import annotations

import importlib.util
from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from harness.domain.errors import ManifestInvalid
from harness.domain.loop import GateInput, GateResult

type GateFn = Callable[[GateInput], GateResult]


class GateProvider(Protocol):
    def gate(self, agent: str, name: str) -> GateFn:
        """The named gate of an agent. Raises ManifestInvalid when it does not exist."""
        ...


class ModuleGates:
    """Loads `<agents_dir>/<agent>/phases.py` and returns its gate functions."""

    def __init__(self, agents_dir: Path) -> None:
        self._dir = agents_dir
        self._loaded: dict[str, dict[str, object]] = {}

    def gate(self, agent: str, name: str) -> GateFn:
        namespace = self._namespace(agent)
        fn = namespace.get(name)
        if not callable(fn):
            raise ManifestInvalid(f"agent {agent!r} has no gate function {name!r}")
        return fn  # pyright: ignore[reportReturnType]  # a gate takes GateInput, returns GateResult

    def _namespace(self, agent: str) -> dict[str, object]:
        if agent not in self._loaded:
            path = self._dir / agent / "phases.py"
            spec = importlib.util.spec_from_file_location(f"agent_phases_{agent}", path)
            if spec is None or spec.loader is None or not path.is_file():
                raise ManifestInvalid(f"agent {agent!r} has no phases.py at {path}")
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            self._loaded[agent] = vars(module)
        return self._loaded[agent]
