"""Errors raised by the model switch."""

from harness.domain.errors import HarnessError


class SchemaMismatch(HarnessError):
    """The schema asked for does not match the output schema of the purpose."""


class DuplicateRule(HarnessError):
    """A fake rule is already registered for this purpose."""
