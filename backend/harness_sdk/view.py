"""Per-agent SDK view: after `restrict(...)`, importing an SDK module the agent lacks fails."""

import sys
from collections.abc import Iterable, Sequence
from importlib.abc import MetaPathFinder
from importlib.machinery import ModuleSpec
from types import ModuleType

from harness_sdk.catalog import ALWAYS_AVAILABLE

_PACKAGE = "harness_sdk"
_ALWAYS = frozenset(ALWAYS_AVAILABLE)


class ModuleNotAllowed(ImportError):
    """The agent's tool view does not include this SDK module."""


class _Guard(MetaPathFinder):
    def __init__(self, allowed: frozenset[str]) -> None:
        self._allowed = allowed

    def find_spec(
        self,
        fullname: str,
        path: Sequence[str] | None,
        target: ModuleType | None = None,
    ) -> ModuleSpec | None:
        parts = fullname.split(".")
        if parts[0] == _PACKAGE and len(parts) > 1 and parts[1] not in _ALWAYS | self._allowed:
            raise ModuleNotAllowed(
                f"harness_sdk.{parts[1]} is not available to this agent; "
                f"allowed modules: {', '.join(sorted(self._allowed)) or 'none'}"
            )
        return None


def restrict(allowed_modules: Iterable[str]) -> None:
    """Make only `allowed_modules` importable from harness_sdk (already imported ones too)."""
    allowed = frozenset(allowed_modules)
    for name in list(sys.modules):
        parts = name.split(".")
        if parts[0] == _PACKAGE and len(parts) > 1 and parts[1] not in _ALWAYS | allowed:
            del sys.modules[name]
            if len(parts) == 2 and _PACKAGE in sys.modules:
                # `from harness_sdk import x` finds an attribute before it asks the finders
                sys.modules[_PACKAGE].__dict__.pop(parts[1], None)
    sys.meta_path.insert(0, _Guard(allowed))
