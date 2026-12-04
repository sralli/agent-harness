"""Step checks: what the harness verifies about a step's saved output, in code, before it passes.

A skill declares in `SKILL.md` which artifacts it must save and what they must hold (an output
contract). `ContractChecker` reads what the run saved, through the user-scoped artifact store,
and returns one line per problem, each naming the kind, the item and the fix. Checks never call a
model and never raise for bad content: a problem is a `CheckFailure`.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from harness.core.loop.contract_cites import CiteLookup
from harness.core.loop.contract_ground import EvidenceLookup, ground
from harness.core.loop.contract_paths import as_list, as_obj, dotted, present
from harness.core.loop.contract_rules import RULES, LegalWords, RuleEnv, describe
from harness.core.loop.run_results import SAVING_TOOLS
from harness.core.loop.thread_outputs import OutputScope
from harness.domain.context import StepContext
from harness.domain.records import ArtifactRecord
from harness.domain.results import CodeRunResult, GroundSpec, OutputContract, SdkCall, Skill
from harness.domain.types import ArtifactStatus, CodeRunStatus, ToolOutcome
from harness.ports import ArtifactStore, EvidenceStore

INTAKE_KIND = "invention-record-"
MARKERS = ("unknown", "unverified")


@dataclass(frozen=True)
class CheckFailure:
    check: str  # short name, e.g. "contract.missing_kind"
    detail: str  # one line the model can act on, naming the kind, field and item


class StepChecker(Protocol):
    def outputs_brief(self, skill: Skill) -> str:
        """The declared output contract as short text for the model's step brief."""
        ...

    async def check(
        self, ctx: StepContext, skill: Skill, run: CodeRunResult, asked: bool = False
    ) -> list[CheckFailure]:
        """Problems in what the run saved; empty when the output passes. When `asked` is set the
        run stopped to ask the person, so artifacts it has not saved yet are not missing."""
        ...


class NoChecks:
    """No contract: nothing is added to the brief and nothing fails."""

    def outputs_brief(self, skill: Skill) -> str:  # noqa: ARG002
        return ""

    async def check(
        self,
        ctx: StepContext,  # noqa: ARG002
        skill: Skill,  # noqa: ARG002
        run: CodeRunResult,  # noqa: ARG002
        asked: bool = False,  # noqa: ARG002
    ) -> list[CheckFailure]:
        return []


def kind_matches(declared: str, kind: str) -> bool:
    return kind.startswith(declared[:-1]) if declared.endswith("*") else kind == declared


def _ground_line(spec: GroundSpec) -> str:
    parts = [f"{spec.at}: carries " + ", ".join(spec.require)] if spec.require else []
    for state, keys in spec.states.items():
        needs = ", ".join(keys) if keys else "nothing more"
        label = "no state" if state == "_default" else f"{spec.state_key}={state}"
        parts.append(f"{spec.at}: {label} needs {needs}")
    return "; ".join(parts)


def _contract_brief(contract: OutputContract) -> str:
    shape = {"object": "JSON object", "list": "JSON list", "text": "text"}[contract.shape]
    head = f"- `{contract.kind}` ({shape}{'' if contract.required else ', when the step saves it'})"
    if contract.fields:
        head += " with " + ", ".join(contract.fields)
    lines = [head + "."]
    lines += [f"  {_ground_line(g)}." for g in contract.grounded]
    lines += [f"  Rule: {describe(r)}." for r in contract.rules]
    return "\n".join(lines)


class ContractChecker:
    """Checks a run's saved artifacts against the skill's `outputs:` contract."""

    def __init__(
        self,
        artifacts: ArtifactStore,
        evidence: EvidenceStore,
        legal: LegalWords,
        outputs: OutputScope,
    ) -> None:
        self._artifacts = artifacts
        self._evidence = evidence
        self._legal = legal
        self._outputs = outputs

    def outputs_brief(self, skill: Skill) -> str:
        if not skill.outputs:
            return ""
        lines = ["Save these artifacts. The harness checks them in code:"]
        lines += [_contract_brief(c) for c in skill.outputs]
        lines.append(
            "Every claim cites an excerpt_id or source_id, or says unknown or unverified "
            "with a reason."
        )
        return "\n".join(lines)

    async def check(
        self, ctx: StepContext, skill: Skill, run: CodeRunResult, asked: bool = False
    ) -> list[CheckFailure]:
        if run.status is not CodeRunStatus.OK or not skill.outputs:
            return []
        saved = await self._saved(ctx.user_id, run.calls)
        evidence = EvidenceLookup(self._evidence, ctx.user_id, run.calls)
        cites = CiteLookup(self._artifacts, ctx.user_id, run.calls)
        env = RuleEnv(
            legal=self._legal,
            intake_ids=lambda: self._intake_ids(ctx),
            cite_problem=cites.problem,
            calls=run.calls,
        )
        out: list[CheckFailure] = []
        for contract in skill.outputs:
            rows = [r for r in saved if kind_matches(contract.kind, r.kind)]
            if not rows and contract.required and not asked:
                out.append(
                    CheckFailure(
                        "contract.missing_kind",
                        f"{skill.name} must save an artifact of kind '{contract.kind}' and this "
                        "run saved none; save it with artifacts.save",
                    )
                )
            for row in rows:
                out += await self._check_one(contract, row, evidence, env)
        return out

    async def _saved(self, user_id: UUID, calls: list[SdkCall]) -> list[ArtifactRecord]:
        wanted: dict[tuple[str, int | None], None] = {}
        for call in calls:
            if call.tool not in SAVING_TOOLS or call.result.outcome is not ToolOutcome.OK:
                continue
            data = call.result.data
            if "artifact_id" in data and "version" in data:
                wanted[(str(data["artifact_id"]), int(data["version"]))] = None
            elif "form_id" in data:  # forms.fill names the form; its saved version is the latest
                wanted[(str(data["form_id"]), None)] = None
        rows: dict[tuple[str, int], ArtifactRecord] = {}
        for artifact_id, version in wanted:
            row = await self._artifacts.get(user_id, artifact_id, version)
            if row is not None:
                rows[(row.artifact_id, row.version)] = row
        return list(rows.values())

    async def _intake_ids(self, ctx: StepContext) -> list[str]:
        """The inventions in this thread's current intake records, as its steps saved them."""
        latest: dict[str, ArtifactRecord] = {}
        for ref in await self._outputs.refs(ctx.user_id, ctx.thread_id):
            row = await self._artifacts.get(ctx.user_id, ref.id, ref.version)
            if (
                row is not None
                and row.kind.startswith(INTAKE_KIND)
                and row.status is ArtifactStatus.CURRENT
            ):
                known = latest.get(row.artifact_id)
                latest[row.artifact_id] = (
                    row if known is None or row.version > known.version else known
                )
        ids: list[str] = []
        for row in latest.values():
            invention = dotted(_parse(row.content), "invention_id")
            if isinstance(invention, str):
                ids.append(invention)
        return sorted(ids)

    async def _check_one(
        self, contract: OutputContract, row: ArtifactRecord, evidence: EvidenceLookup, env: RuleEnv
    ) -> list[CheckFailure]:
        kind = row.kind
        content = _parse(row.content)
        if contract.shape == "text":
            ok = bool(row.content.strip())
            return [] if ok else [CheckFailure("contract.empty", f"{kind} is empty; save the text")]
        shaped = as_obj(content) if contract.shape == "object" else as_list(content)
        if shaped is None:
            return [
                CheckFailure(
                    "contract.shape",
                    f"{kind} must be saved as a JSON {contract.shape}; save it with json.dumps",
                )
            ]
        top = as_obj(content) or {}
        out = [
            CheckFailure(
                "contract.missing_field",
                f"{kind} is missing field '{f}'; add it (use an explicit Unknown if not known)",
            )
            for f in contract.fields
            if not present_key(top, f)
        ]
        for spec in contract.grounded:
            out += [CheckFailure(c, d) for c, d in await ground(kind, content, spec, evidence)]
        for rule in contract.rules:
            if rule.name not in RULES:
                out.append(CheckFailure("contract.unknown_rule", f"{kind}: no rule '{rule.name}'"))
                continue
            out += [
                CheckFailure(f"contract.rule.{rule.name}", f"{kind} {d}")
                for d in await RULES[rule.name][0](env, content, rule)
            ]
        out += [
            CheckFailure("contract.marker_reason", f"{kind} {d}")
            for d in _bare_markers(content, "")
        ]
        return out


def present_key(content: dict[str, object], key: str) -> bool:
    value = content.get(key)
    return value is not None and not (isinstance(value, str) and not value.strip())


def _parse(text: str) -> object:
    try:
        return json.loads(text)
    except ValueError:
        return None


def _bare_markers(value: object, loc: str) -> list[str]:
    """An explicit unknown or unverified marker must say why."""
    out: list[str] = []
    node, items = as_obj(value), as_list(value)
    if node is not None:
        if node.get("kind") in MARKERS and not present(node.get("reason")):
            out.append(f"{loc or 'the content'} is marked {node['kind']} with no reason; say why")
        for key, child in node.items():
            out += _bare_markers(child, f"{loc}.{key}" if loc else key)
    elif items is not None:
        for i, child in enumerate(items):
            out += _bare_markers(child, f"{loc}[{i}]")
    return out
