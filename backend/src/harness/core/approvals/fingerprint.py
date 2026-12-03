"""The fingerprint of an exact action: what a person approves is what gets sent."""

from __future__ import annotations

from uuid import UUID

from harness.domain.keys import stable_hash
from harness.domain.types import VersionRef


def approval_fingerprint(
    user_id: UUID,
    agent: str,
    tool: str,
    recipient: str,
    packet: VersionRef,
    input_versions: list[VersionRef],
) -> str:
    """hash(user, agent, tool, recipient, packet_id@version, input versions)."""
    return stable_hash(
        [str(user_id), agent, tool, recipient, str(packet), sorted(str(v) for v in input_versions)]
    )


def send_key(packet: VersionRef) -> str:
    """One delivery per packet version, whoever approved it and however often it is retried."""
    return str(packet)
