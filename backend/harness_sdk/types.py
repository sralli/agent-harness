"""Shared SDK value types."""

from typing import TypedDict


class VersionRef(TypedDict):
    """One version of an artifact: {"id": ..., "version": ...}."""

    id: str
    version: int
