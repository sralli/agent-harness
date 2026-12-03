"""E2E tests share the per-test database of the ask tests."""

from tests.asks.conftest import database_url

__all__ = ["database_url"]
