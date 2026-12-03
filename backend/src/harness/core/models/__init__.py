"""Model switch core: reuse layer and the fake-rule framework. Imports domain and ports only."""

from harness.core.models.errors import DuplicateRule, SchemaMismatch
from harness.core.models.fake_engine import FakeEngine, RuleFn, RuleRegistry
from harness.core.models.switch import ModelSwitch

__all__ = ["DuplicateRule", "FakeEngine", "ModelSwitch", "RuleFn", "RuleRegistry", "SchemaMismatch"]
