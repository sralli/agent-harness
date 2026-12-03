"""Model switch core: reuse layer and the fake-rule framework. Imports domain and ports only."""

from harness.core.models.errors import SchemaMismatch
from harness.core.models.fake_engine import FakeEngine, RuleFn, RuleRegistry
from harness.core.models.switch import ModelSwitch

__all__ = ["FakeEngine", "ModelSwitch", "RuleFn", "RuleRegistry", "SchemaMismatch"]
