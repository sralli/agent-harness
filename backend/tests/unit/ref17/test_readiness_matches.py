"""REF17: only a request to mark an invention or packet ready gets the readiness reply."""

from __future__ import annotations

import pytest

from harness.api.readiness_command import ReadinessCommand


@pytest.mark.parametrize(
    "message",
    [
        "Set up a complete competitor review for a small bakery",
        "Make a list of vendors and tell me when done",
        "Consider the done deals in this market",
        "Call the ready-made suppliers",
    ],
)
def test_requests_for_work_are_not_readiness_requests(message: str) -> None:
    assert not ReadinessCommand.matches(message)


@pytest.mark.parametrize(
    "message",
    [
        "mark INV-2 as ready",
        "Please make INV-3 complete",
        "set the packet to done",
        "Declare this candidate ready",
        "mark INV-1 and INV-2 ready",
    ],
)
def test_marking_a_named_invention_or_packet_is_one(message: str) -> None:
    assert ReadinessCommand.matches(message)
