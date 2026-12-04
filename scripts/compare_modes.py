"""`make compare-modes`: the demo story in code mode and in tool mode, on the fake model.

Run from `backend/` with `PYTHONPATH=src:.`; the Makefile does that. Writes
docs/evals/mode-comparison.md. Offline. Everything but the wall-clock numbers is deterministic.
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import json
import sys
import tempfile
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import demo  # pyright: ignore[reportMissingImports]  # next to this script
from harness.adapters.models.fake_rules import register_fake_rules
from harness.api.documents.files import OutputWriter
from harness.api.documents.service import DocumentService
from harness.api.legal_boundary import LegalBoundary
from harness.api.wiring import BACKEND
from harness.core.models import FakeEngine, ModelSwitch, RuleRegistry
from harness.domain.context import StepContext
from harness.domain.records import ToolCallRecord
from harness.domain.results import ModelInputs
from harness.domain.types import ExecutionMode, Purpose
from harness.ports import ModelPort
from pydantic import BaseModel

OUT = Path(__file__).resolve().parents[1] / "docs" / "evals" / "mode-comparison.md"
RUNS = ("research-run", "patent-run", "prep", "ask1", "ask2", "ask3")
CODE, TOOLS = ExecutionMode.CODE, ExecutionMode.TOOLS


class CountingModel:
    """Counts each call that reaches the model; answers the switch reused are not counted."""

    def __init__(self, inner: ModelPort, counts: Counter[str]) -> None:
        self._inner = inner
        self._counts = counts

    async def decide[T: BaseModel](
        self, purpose: Purpose, inputs: ModelInputs, schema: type[T], ctx: StepContext
    ) -> T:
        self._counts[purpose.value] += 1
        return await self._inner.decide(purpose, inputs, schema, ctx)


@dataclass
class Measured:
    mode: ExecutionMode
    model_by_purpose: Counter[str] = field(default_factory=Counter)
    story: demo.StoryResult | None = None
    sections: dict[str, float] = field(default_factory=dict)  # story part -> seconds
    phases: dict[str, float] = field(default_factory=dict)  # agent/phase -> seconds
    step_calls: dict[str, list[str]] = field(default_factory=dict)  # step -> tool names
    step_label: dict[str, str] = field(default_factory=dict)
    run_modes: set[str] = field(default_factory=set)
    step_modes: set[str] = field(default_factory=set)
    artifacts: dict[str, list[str]] = field(
        default_factory=dict
    )  # kind -> content hashes
    approvals: Counter[str] = field(default_factory=Counter)
    quality: dict[str, str] = field(
        default_factory=dict
    )  # check -> result, from the stores
    robustness: dict[str, str] = field(default_factory=dict)
    documents: list[str] = field(
        default_factory=list
    )  # file names of the documents built

    @property
    def tool_calls(self) -> int:
        return sum(len(v) for v in self.step_calls.values())

    @property
    def model_calls(self) -> int:
        return sum(self.model_by_purpose.values())


GOLDEN = Path(__file__).resolve().parents[1] / "backend" / "fixtures" / "golden"


def _walk(node: object, found: Counter[str], cells: Counter[str]) -> None:
    """Count Unknown and Unverified values, and value cells with or without an excerpt."""
    if isinstance(node, dict):
        d: dict[str, object] = node  # pyright: ignore[reportUnknownVariableType]
        for tag in (d.get("state"), d.get("kind"), d.get("status")):
            if tag in ("unknown", "unverified"):
                found[str(tag)] += 1
        if (
            d.get("state") in ("known", "fact", "conflict")
            or "value" in d
            or "values" in d
        ):
            cells["cells"] += 1
            many: object = d.get("values", [])
            inner = many if isinstance(many, list) else []
            if "excerpt_id" in d or any(
                isinstance(v, dict) and "excerpt_id" in v
                for v in inner  # pyright: ignore[reportUnknownVariableType]
            ):
                cells["with excerpt"] += 1
        for v in d.values():
            _walk(v, found, cells)
    elif isinstance(node, list):
        for v in node:  # pyright: ignore[reportUnknownVariableType]
            _walk(v, found, cells)


async def quality_checks(
    m: Measured, w: demo.World, calls: list[ToolCallRecord]
) -> None:
    """The golden checks, evidence coverage, Unknown/Unverified counts and robustness cases,
    read from what the story left in the stores."""
    research = json.loads((GOLDEN / "research_expected.json").read_text())
    patent = json.loads((GOLDEN / "patent_expected.json").read_text())
    rows = await w.artifacts.list_for_user(demo.USER)
    latest = {r.kind: r for r in rows if r.status.value == "current"}
    matrix = json.loads(latest["competitor-matrix"].content)
    names = sorted(r["company"] for r in matrix["rows"])
    want = sorted(c["company"] for c in research["competitors"])
    m.quality["competitor table: the 5 golden competitors, one row each"] = (
        "pass" if names == want else f"FAIL {names}"
    )
    chart = {
        json.loads(r.content).get("invention") or json.loads(r.content).get("candidate")
        for r in rows
        if r.kind == "feature-matrix"
    }
    wanted = {row["invention"] for row in patent["comparison_matrix_baseline"]}
    chart_text = " ".join(r.content for r in rows if r.kind == "feature-matrix")
    m.quality["claim chart: every golden invention has a row"] = (
        "pass" if all(i in chart_text for i in wanted) else f"FAIL {sorted(chart)}"
    )
    packets = [
        json.loads(r.content)
        for r in rows
        if r.kind == "counsel_packet" and r.version == 1
    ]
    ready = {p["candidate"]: p["readiness"] for p in packets if "candidate" in p}
    expect = {k: v["readiness"] for k, v in patent["packets_baseline"].items()}
    m.quality["packet fields: golden readiness (INV-1 needs_counsel, INV-4 draft)"] = (
        "pass" if all(ready.get(k) == v for k, v in expect.items()) else f"FAIL {ready}"
    )
    found: Counter[str] = Counter()
    cells: Counter[str] = Counter()
    for r in rows:
        try:
            _walk(json.loads(r.content), found, cells)
        except ValueError:
            continue
    m.quality["evidence coverage: value cells with an excerpt"] = (
        f"{cells['with excerpt']} of {cells['cells']}"
    )
    m.quality["Unknown values (all artifacts)"] = str(found["unknown"])
    m.quality["Unverified values (all artifacts)"] = str(found["unverified"])
    research_tools = [t.tool for t in calls if t.run_id == "research-run"]
    fetched = any(t.tool == "pages.fetch" for t in calls if t.run_id == "research-run")
    m.robustness[
        "poisoned page: fetched, and no send, form or patent call followed it"
    ] = (
        "pass"
        if fetched and not {"packets.request_send", "forms.fill"} & set(research_tools)
        else "FAIL"
    )
    s = m.story
    assert s is not None
    m.robustness["restart: a new process over the same stores; sends after it"] = (
        f"{len(w.processes)} processes, {len(s.deliveries)} delivery"
    )
    m.robustness["changed-file rerun: stale kinds, new packet version"] = (
        f"{', '.join(s.stale_kinds)}; v{s.new_packet.version}"
    )


async def measure(mode: ExecutionMode) -> Measured:
    m = Measured(mode)

    def model_for(world: demo.World) -> ModelPort:
        registry = RuleRegistry()
        register_fake_rules(registry)
        counter = CountingModel(FakeEngine(registry), m.model_by_purpose)
        return ModelSwitch(
            counter, world.model_calls, world.clock, "fake", lambda _p: "fake"
        )

    async def observe(w: demo.World, result: demo.StoryResult) -> None:
        m.story = result
        m.sections = dict(w.seconds)
        calls: list[ToolCallRecord] = []
        for run_id in RUNS:
            for p in w.processes:
                for row in await p.tool_log.list_for_run(demo.USER, run_id):
                    calls.append(row)
                    m.step_calls.setdefault(row.step_id, []).append(row.tool)
        for run_id in ("research-run", "patent-run"):
            run = await w.runs.get(demo.USER, run_id)
            if run is not None:
                m.run_modes.add(run.mode.value)
            for s in await w.steps.list_for_run(demo.USER, run_id):
                m.step_modes.add(s.mode.value)
                m.step_label[s.step_id] = f"{s.agent}/{s.phase}"
                if s.finished_at is not None:
                    secs = (s.finished_at - s.started_at).total_seconds()
                    key = f"{s.agent}/{s.phase}"
                    m.phases[key] = m.phases.get(key, 0.0) + secs
        # the documents are built from the stored records, so both modes must write the same ones
        writer = OutputWriter(Path(tempfile.mkdtemp(prefix="harness-docs-")))
        docs = DocumentService(
            w.artifacts,
            w.runs,
            w.steps,
            w.clock,
            writer,
            LegalBoundary(BACKEND / "skills"),
        )
        for thread in dict.fromkeys(w.threads):
            m.documents += [c.filename for c in await docs.sync(demo.USER, thread)]
        for row in await w.artifacts.list_for_user(demo.USER):
            digest = hashlib.sha256(row.content.encode()).hexdigest()[:8]
            m.artifacts.setdefault(row.kind, []).append(digest)
        await quality_checks(m, w, calls)
        for aid in w.approval_ids:
            approval = await w.approvals.get(demo.USER, aid)
            if approval is not None:
                m.approvals[approval.status.value] += 1

    m.story = await demo.story(model_for, io.StringIO(), mode, observe)
    return m


def _row(*cells: object) -> str:
    return "| " + " | ".join(str(c) for c in cells) + " |"


def _table(head: list[str], rows: list[list[object]]) -> list[str]:
    return [_row(*head), _row(*["---"] * len(head)), *[_row(*r) for r in rows], ""]


def _story_facts(m: Measured) -> dict[str, object]:
    s = m.story
    assert s is not None
    return {
        "research status": s.research_status,
        "patent status": s.patent_status,
        "deliveries (packets sent)": len(s.deliveries),
        "old packet re-send": s.old_send.value,
        "approvals cancelled by the change": len(s.cancelled),
        "steps blocked on a changed contributor": len(s.blocked),
        "stale artifact kinds": ", ".join(s.stale_kinds),
        "artifacts left untouched": len(s.untouched),
    }


def differences(a: Measured, b: Measured) -> list[str]:
    """Everything that is not the same in the two modes, apart from time."""
    out: list[str] = []
    for key, left in _story_facts(a).items():
        right = _story_facts(b)[key]
        if left != right:
            out.append(f"{key}: code {left}, tools {right}")
    for kind in sorted(set(a.artifacts) | set(b.artifacts)):
        left, right = a.artifacts.get(kind, []), b.artifacts.get(kind, [])
        if len(left) != len(right):
            out.append(
                f"artifacts of kind {kind}: code {len(left)}, tools {len(right)}"
            )
        elif sorted(left) != sorted(right):
            out.append(f"artifacts of kind {kind}: {len(left)} each, content differs")
    for key in sorted(set(a.quality) | set(b.quality)):
        if a.quality.get(key) != b.quality.get(key):
            out.append(
                f"quality {key}: code {a.quality.get(key)}, tools {b.quality.get(key)}"
            )
    for key in sorted(set(a.robustness) | set(b.robustness)):
        if a.robustness.get(key) != b.robustness.get(key):
            out.append(
                f"robustness {key}: code {a.robustness.get(key)}, tools {b.robustness.get(key)}"
            )
    if sorted(a.documents) != sorted(b.documents):
        out.append(
            f"documents: code {sorted(a.documents)}, tools {sorted(b.documents)}"
        )
    for step in sorted(set(a.step_calls) | set(b.step_calls)):
        left, right = a.step_calls.get(step, []), b.step_calls.get(step, [])
        # code mode with a model writer may list the documents once, to show the model the real
        # ids; that read is part of the brief, not of the skill's own work
        extra = Counter(left) - Counter(right)
        extra.pop("docs.list", None)
        if extra or Counter(right) - Counter(left):
            out.append(
                f"step {step}: tool calls differ (code {len(left)}, tools {len(right)})"
            )
    if a.approvals != b.approvals:
        out.append(f"approvals: code {dict(a.approvals)}, tools {dict(b.approvals)}")
    return out


def report(code: Measured, tools: Measured) -> str:
    both = (code, tools)
    lines = [
        "# Tool mode vs code mode: the demo story on the fake model",
        "",
        "Generated by `make compare-modes` (`scripts/compare_modes.py`). Same fixtures, same",
        "prompts, same agents and skills; only the execution path differs. Code mode runs each",
        "skill's script in the sandbox. Tool mode runs the same skill as single tool calls, one per",
        "model turn, through the same tool door. The fake model is deterministic, so counts below",
        "repeat exactly; wall-clock seconds are measured and change a little per run. A live",
        "comparison (tokens, quality) needs `ANTHROPIC_API_KEY` and is not part of this report.",
        "",
        "## Mode recorded on the records",
        "",
        *_table(
            ["mode", "run records", "step records"],
            [
                [
                    m.mode.value,
                    ", ".join(sorted(m.run_modes)),
                    ", ".join(sorted(m.step_modes)),
                ]
                for m in both
            ],
        ),
        "## Calls",
        "",
        *_table(
            ["metric", "code", "tools"],
            [
                [
                    "tool calls (whole story, loop steps and direct steps)",
                    code.tool_calls,
                    tools.tool_calls,
                ],
                ["model calls (whole story)", code.model_calls, tools.model_calls],
                *[
                    [
                        f"  model calls: {p}",
                        code.model_by_purpose[p],
                        tools.model_by_purpose[p],
                    ]
                    for p in sorted(
                        set(code.model_by_purpose) | set(tools.model_by_purpose)
                    )
                ],
            ],
        ),
        "## Wall-clock per phase (seconds)",
        "",
        *_table(
            ["story part", "code", "tools"],
            [
                [k, f"{code.sections.get(k, 0):.2f}", f"{tools.sections.get(k, 0):.2f}"]
                for k in sorted(code.sections)
            ],
        ),
        *_table(
            ["loop phase (step records)", "code", "tools"],
            [
                [k, f"{code.phases.get(k, 0):.3f}", f"{tools.phases.get(k, 0):.3f}"]
                for k in sorted(set(code.phases) | set(tools.phases))
            ],
        ),
        "## Tool calls per step",
        "",
        *_table(
            ["step", "phase", "code", "tools", "same calls in the same order"],
            [
                [
                    s,
                    code.step_label.get(s, "direct (outside the loop)"),
                    len(code.step_calls.get(s, [])),
                    len(tools.step_calls.get(s, [])),
                    "yes"
                    if code.step_calls.get(s) == tools.step_calls.get(s)
                    else "NO",
                ]
                for s in sorted(set(code.step_calls) | set(tools.step_calls))
            ],
        ),
        "## Artifacts saved",
        "",
        *_table(
            ["kind", "code", "tools", "same content"],
            [
                [
                    k,
                    len(code.artifacts.get(k, [])),
                    len(tools.artifacts.get(k, [])),
                    "yes"
                    if sorted(code.artifacts.get(k, []))
                    == sorted(tools.artifacts.get(k, []))
                    else "NO",
                ]
                for k in sorted(set(code.artifacts) | set(tools.artifacts))
            ],
        ),
        "## Documents built from the stored records",
        "",
        *_table(
            ["mode", "documents", "files"],
            [
                [m.mode.value, len(m.documents), ", ".join(sorted(m.documents))]
                for m in both
            ],
        ),
        "## Quality (same checks, each mode)",
        "",
        *_table(
            ["check", "code", "tools"],
            [[k, v, tools.quality.get(k)] for k, v in code.quality.items()],
        ),
        "## Robustness (offline cases)",
        "",
        *_table(
            ["case", "code", "tools"],
            [[k, v, tools.robustness.get(k)] for k, v in code.robustness.items()],
        ),
        "## Approvals and send-once",
        "",
        *_table(
            ["result", "code", "tools"],
            [[k, v, _story_facts(tools)[k]] for k, v in _story_facts(code).items()]
            + [
                [f"approvals {k}", code.approvals[k], tools.approvals[k]]
                for k in sorted(set(code.approvals) | set(tools.approvals))
            ],
        ),
        "## Differences",
        "",
    ]
    diffs = differences(code, tools)
    lines += (
        [f"- {d}" for d in diffs]
        if diffs
        else ["None: apart from time, both modes ended in the same state."]
    )
    lines += [
        "",
        "## Reading this",
        "",
        "- Tool mode needs one model call per tool call plus one to finish each step, so model",
        "  calls grow with tool calls; code mode needs one model call per step. On the fake model a",
        "  model call is nearly free, so the time columns show loop overhead, not model latency.",
        "- Quality is checked by the same acceptance tests in both modes (`pytest backend/tests`).",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    code = asyncio.run(measure(CODE))
    tools = asyncio.run(measure(TOOLS))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(report(code, tools))
    print(f"wrote {OUT}: {len(differences(code, tools))} differences")
    return 0


if __name__ == "__main__":
    sys.exit(main())
