"""Artifact tools."""

from typing import Any

from harness_sdk.client import call


def save(
    kind: str,
    content: str,
    inputs: list[dict[str, Any]] | None = None,  # Any: {"id", "version"}
) -> dict[str, Any]:  # Any: JSON
    """Save a versioned artifact. Returns {"artifact_id", "version"}.

    `inputs` lists the versions this artifact was built from: [{"id": ..., "version": ...}].
    """
    return call("artifacts.save", {"kind": kind, "content": content, "inputs": inputs or []})
