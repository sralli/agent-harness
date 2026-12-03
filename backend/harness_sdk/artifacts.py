"""Artifact tools."""

from typing import Any

from harness_sdk.client import call


def save(kind: str, content: str, inputs: list[str] | None = None) -> dict[str, Any]:  # Any: JSON
    """Save a versioned artifact. Returns {"artifact_id", "version"}."""
    return call("artifacts.save", {"kind": kind, "content": content, "inputs": inputs or []})
