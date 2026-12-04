"""Fake model rules (WP22): deterministic rules per purpose that read the facts they are given."""

from collections.abc import Callable, Mapping
from types import MappingProxyType
from typing import Any, Protocol

from harness.adapters.models.fake_rules.extract import extract_invention_rule
from harness.adapters.models.fake_rules.findings import type_finding_rule, verify_results_rule
from harness.adapters.models.fake_rules.next_action import MAX_SUBAGENTS, next_action_rule
from harness.adapters.models.fake_rules.report import report_rule
from harness.adapters.models.fake_rules.route import route_rule
from harness.adapters.models.fake_rules.summarize import summarize_rule
from harness.adapters.models.fake_rules.tool_call import tool_call_rule
from harness.adapters.models.fake_rules.write_code import write_code_rule
from harness.domain.context import StepContext
from harness.domain.results import ModelInputs
from harness.domain.types import Purpose

# Same shape as `harness.core.models.RuleFn`; adapters may not import core, so it is restated.
type Rule = Callable[[ModelInputs, StepContext], dict[str, Any]]  # Any: JSON answer


class RuleRegistrar(Protocol):
    """What `harness.core.models.RuleRegistry` offers; wiring passes the real registry."""

    def register(self, purpose: Purpose, rule: Rule) -> None: ...


RULES: Mapping[Purpose, Rule] = MappingProxyType(
    {
        Purpose.ROUTE: route_rule,
        Purpose.NEXT_ACTION: next_action_rule,
        Purpose.EXTRACT_INVENTION: extract_invention_rule,
        Purpose.TYPE_FINDING: type_finding_rule,
        Purpose.VERIFY_RESULTS: verify_results_rule,
        Purpose.SUMMARIZE: summarize_rule,
        Purpose.REPORT: report_rule,
        Purpose.WRITE_CODE: write_code_rule,
        Purpose.TOOL_CALL: tool_call_rule(),
    }
)


def register_fake_rules(registry: RuleRegistrar) -> None:
    """Register one rule per purpose. Called once, from the composition root."""
    for purpose, rule in RULES.items():
        registry.register(purpose, rule)


__all__ = ["MAX_SUBAGENTS", "RULES", "Rule", "RuleRegistrar", "register_fake_rules"]
