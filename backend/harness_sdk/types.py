"""Shared SDK value types."""

from typing import TypedDict


class VersionRef(TypedDict):
    """One version of an artifact: {"id": ..., "version": ...}."""

    id: str
    version: int


class EntityRef(TypedDict):
    """Something with no versions (an invention, a publication, a search result): {"id": ...}."""

    id: str
