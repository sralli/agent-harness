"""Fake engine framework: a registry of rule functions per purpose. Rules live in WP22."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from pydantic import BaseModel

from harness.core.models.errors import DuplicateRule
from harness.domain.context import StepContext
from harness.domain.errors import NotFound
from harness.domain.results import ModelInputs
from harness.domain.types import Purpose

# A rule reads the facts it is given and returns the answer as a JSON object for the schema.
RuleFn = Callable[[ModelInputs, StepContext], dict[str, Any]]  # Any: JSON answer


class RuleRegistry:
    def __init__(self) -> None:
        self._rules: dict[Purpose, RuleFn] = {}

    def register(self, purpose: Purpose, rule: RuleFn) -> None:
        if purpose in self._rules:
            raise DuplicateRule(f"a rule for {purpose.value} is already registered")
        self._rules[purpose] = rule

    def get(self, purpose: Purpose) -> RuleFn:
        rule = self._rules.get(purpose)
        if rule is None:
            raise NotFound(f"no fake rule registered for purpose {purpose.value}")
        return rule


class FakeEngine:
    """ModelPort for fake mode: runs the registered rule for the purpose."""

    def __init__(self, registry: RuleRegistry) -> None:
        self._registry = registry

    async def decide[T: BaseModel](
        self, purpose: Purpose, inputs: ModelInputs, schema: type[T], ctx: StepContext
    ) -> T:
        return schema.model_validate(self._registry.get(purpose)(inputs, ctx))
