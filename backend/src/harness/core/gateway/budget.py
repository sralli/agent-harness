"""Per-run call budget. Only real attempts are charged."""

from __future__ import annotations


class CallBudget:
    def __init__(self, max_calls_per_run: int) -> None:
        self._max = max_calls_per_run
        self._used: dict[str, int] = {}

    def try_charge(self, run_id: str) -> bool:
        """Charge one real attempt. False when the run's budget is used up (nothing charged)."""
        used = self._used.get(run_id, 0)
        if used >= self._max:
            return False
        self._used[run_id] = used + 1
        return True

    def seed(self, run_id: str, used: int) -> None:
        """Start a run at `used` attempts (rebuilt from the call log after a restart)."""
        self._used[run_id] = max(self._used.get(run_id, 0), used)

    def used(self, run_id: str) -> int:
        return self._used.get(run_id, 0)
