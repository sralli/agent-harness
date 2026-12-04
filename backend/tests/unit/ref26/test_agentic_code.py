"""REF26: in code mode the model writes each skill step's code and the harness checks it."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel
from tests.support import ALICE, make_ctx
from tests.unit.test_wp12_loop import (
    BROKEN,
    SAVER,
    Rig,
    ScriptedModel,
    _policy_saver_then_finish,  # pyright: ignore[reportPrivateUsage]
)

from harness.adapters.memory import MemoryArtifactStore, MemoryToolCallLog, SystemClock
from harness.adapters.models.fake_rules.write_code import write_code_rule
from harness.adapters.sandbox.subprocess_runner import SubprocessSandbox as LockedSandbox
from harness.adapters.stub_gateway import StubGateway
from harness.adapters.subprocess_sandbox import SubprocessSandbox
from harness.core.loop.input_summary import input_artifacts
from harness.core.loop.sdk_reference import sdk_reference
from harness.core.loop.step_brief import write_facts
from harness.core.loop.step_checks import CheckFailure, NoChecks
from harness.domain.context import StepContext
from harness.domain.records import ArtifactRecord
from harness.domain.results import CodeRunResult, Limits, ModelInputs, Skill
from harness.domain.types import (
    CodeRunStatus,
    CodeSource,
    CodeWriter,
    EventKind,
    Purpose,
    StepStatus,
)

ASKS = (
    "from harness_sdk import finish\n"
    'finish(\'{"question": "Which segment?", "options": ["A", "B"]}\')\n'
)
THREE_SAVES_THEN_BOOM = (
    "from harness_sdk import artifacts\n"
    "for i in range(3):\n    artifacts.save('k', f'c{i}')\nraise RuntimeError('boom')\n"
)
FIVE_SAVES = (
    "from harness_sdk import artifacts, finish\n"
    "for i in range(5):\n    artifacts.save('k', f'd{i}')\nfinish('ok')\n"
)


class Writer(ScriptedModel):
    """Answers WRITE_CODE with the next code in `codes` (the last one repeats)."""

    def __init__(self, codes: list[str]) -> None:
        super().__init__(_policy_saver_then_finish)
        self.codes = codes
        self.writes: list[ModelInputs] = []

    async def decide[T: BaseModel](
        self, purpose: Purpose, inputs: ModelInputs, schema: type[T], ctx: StepContext
    ) -> T:
        if purpose is not Purpose.WRITE_CODE:
            return await super().decide(purpose, inputs, schema, ctx)
        self.writes.append(inputs)
        code = self.codes[min(len(self.writes), len(self.codes)) - 1]
        return schema.model_validate({"plan": f"try {len(self.writes)}", "code": code})


class Spy:
    """A StepChecker that fails the first calls as scripted and records what it was asked."""

    def __init__(self, scripted: list[list[CheckFailure]]) -> None:
        self.scripted = scripted
        self.runs: list[CodeRunResult] = []

    def outputs_brief(self, skill: Skill) -> str:  # noqa: ARG002
        return "Declared outputs: one artifact of kind k."

    async def check(
        self,
        ctx: StepContext,
        skill: Skill,
        run: CodeRunResult,
        asked: bool = False,  # noqa: ARG002
    ) -> list[CheckFailure]:
        self.runs.append(run)
        return self.scripted.pop(0) if self.scripted else []


def _rig(tmp: Path, model: Writer, **extra: Any) -> Rig:  # Any: LoopDeps fields
    return Rig(tmp, _policy_saver_then_finish, "saver", SAVER, model=model, **extra)


def _skill_step(rig_records: list[Any]) -> Any:  # Any: StepRecord
    return next(r for r in rig_records if r.skill)


async def test_bad_code_is_fed_back_and_fixed_on_the_second_attempt(tmp_path: Path) -> None:
    model = Writer([BROKEN, SAVER])
    rig = _rig(tmp_path, model)
    result = await rig.loop.start(ALICE, "t1", "run1", "who sells sensors?")
    assert result.status == "done"
    assert len(model.writes) == 2
    first, second = model.writes
    assert "history" not in first.facts
    entry = second.facts["history"][0]
    assert entry["code"] == BROKEN and "boom" in entry["error"] and entry["attempt"] == 1
    step = _skill_step(await rig.records())
    assert step.code_source is CodeSource.MODEL and step.fallback_reason is None
    rows = sorted(rig.code_runs._rows.values(), key=lambda r: r.attempt_n)  # pyright: ignore[reportPrivateUsage]
    assert [(r.attempt_n, r.source, r.status) for r in rows] == [
        (1, CodeSource.MODEL, CodeRunStatus.FAILED),
        (2, CodeSource.MODEL, CodeRunStatus.OK),
    ]
    assert [r.plan for r in rows] == ["try 1", "try 2"]


async def test_failed_checks_reach_the_next_attempt_verbatim(tmp_path: Path) -> None:
    failures = [
        CheckFailure("contract.missing_kind", "no artifact of kind 'competitor-leads' was saved"),
        CheckFailure("contract.unknown_field", "leads[0] has no field 'url'"),
    ]
    spy = Spy([failures])
    model = Writer([SAVER, SAVER])
    rig = _rig(tmp_path, model, checker=spy)
    assert (await rig.loop.start(ALICE, "t1", "run1", "go")).status == "done"
    assert len(model.writes) == 2 and len(spy.runs) == 2
    entry = model.writes[1].facts["history"][0]
    assert entry["failed_checks"] == [{"check": f.check, "detail": f.detail} for f in failures]
    assert entry["code"] == SAVER and entry["run_status"] == "ok"
    assert "phase_gate_for_information_only" in entry
    assert "Declared outputs: one artifact of kind k." in model.writes[0].instructions


async def test_three_failed_attempts_run_the_tested_script_and_mark_the_fallback(
    tmp_path: Path,
) -> None:
    model = Writer([BROKEN, BROKEN + "# two\n", BROKEN + "# three\n"])
    rig = _rig(tmp_path, model)
    result = await rig.loop.start(ALICE, "t1", "run1", "go")
    assert result.status == "done"
    assert len(model.writes) == 3
    step = _skill_step(await rig.records())
    assert step.code_source is CodeSource.FALLBACK and step.status is StepStatus.DONE
    assert step.fallback_reason == "model code failed the contract 3 times; ran the tested script"
    rows = sorted(rig.code_runs._rows.values(), key=lambda r: r.attempt_n)  # pyright: ignore[reportPrivateUsage]
    assert [r.source for r in rows] == [CodeSource.MODEL] * 3 + [CodeSource.FALLBACK]
    fallback = rows[-1]
    assert (
        fallback.fallback and fallback.code.endswith(SAVER) and fallback.status is CodeRunStatus.OK
    )
    events = [e for e in rig.events.events if e.kind is EventKind.CODE_FALLBACK]
    assert len(events) == 1 and events[0].payload["reason"] == step.fallback_reason


async def test_a_failing_check_three_times_also_falls_back(tmp_path: Path) -> None:
    always = [[CheckFailure("contract.missing_kind", "nothing saved")] for _ in range(3)]
    model = Writer([SAVER])
    rig = _rig(tmp_path, model, checker=Spy(always))
    assert (await rig.loop.start(ALICE, "t1", "run1", "go")).status == "done"
    assert len(model.writes) == 3
    step = _skill_step(await rig.records())
    assert step.code_source is CodeSource.FALLBACK


async def test_a_question_is_pushed_back_twice_then_accepted_for_a_skill_that_does_not_ask(
    tmp_path: Path,
) -> None:
    spy = Spy([[CheckFailure("contract.missing_kind", "would fail if it were checked")]])
    model = Writer([ASKS])
    rig = _rig(tmp_path, model, checker=spy)
    result = await rig.loop.start(ALICE, "t1", "run1", "go")
    assert result.status == "paused" and result.question == "Which segment?"
    assert (
        len(model.writes) == 3 and len(spy.runs) == 2
    )  # attempts 1 and 2 check the saved artifacts
    checks = model.writes[1].facts["history"][0]["failed_checks"]
    assert [c["check"] for c in checks] == ["contract.missing_kind", "ask.too_early"]
    check = checks[1]
    assert check["detail"].startswith("You asked: Which segment? Before asking, read ")
    step = _skill_step(await rig.records())
    assert step.code_source is CodeSource.MODEL


async def test_a_skill_that_asks_may_ask_at_once(tmp_path: Path) -> None:
    model = Writer([ASKS])
    rig = _rig(tmp_path, model, inputs="inputs: [answers]\n")
    result = await rig.loop.start(ALICE, "t1", "run1", "go")
    assert result.status == "paused" and len(model.writes) == 1


async def test_the_brief_shows_input_content_cut_with_a_note_and_allows_artifacts_get(
    tmp_path: Path,
) -> None:
    store = MemoryArtifactStore()
    long = "x" * 5000
    await store.save(
        ArtifactRecord(
            artifact_id="a1",
            version=1,
            kind="note",
            user_id=ALICE,
            content=long,
            content_hash="h",
            created_at=datetime(2026, 1, 1, tzinfo=UTC),
        )  # fmt: skip
    )
    entries = await input_artifacts(store, ALICE, ["a1@1"], 4000)
    assert len(entries[0]["content"]) == 4000 and "trimmed" in entries[0]["content_note"]
    short = await input_artifacts(store, ALICE, ["a1@1"], 6000)
    assert short[0]["content"] == long and "content_note" not in short[0]
    sdk = sdk_reference(("artifacts.get",))
    assert "artifacts.get(" in sdk


async def test_documents_the_skill_names_are_sampled_through_the_door() -> None:
    from harness.core.loop.step_inputs import document_samples
    from harness.domain.results import ToolResult
    from harness.domain.types import ToolOutcome

    big = "\n".join(f"line {i}" for i in range(100))
    calls: list[tuple[str, dict[str, Any]]] = []

    class Door:
        async def call(self, ctx: StepContext, tool: str, args: dict[str, Any]) -> ToolResult:
            calls.append((tool, args))
            data: dict[str, Any] = (
                {"items": [{"id": "notes/a"}, {"id": "other/b"}]}
                if tool == "docs.list"
                else {"id": args["id"], "text": big if args["id"] == "venture/overview" else "tiny"}
            )
            return ToolResult(tool=tool, outcome=ToolOutcome.OK, call_key="k", data=data)

    skill = Skill(
        name="s", version="1", description="d", script="", scripts=[],
        tools=["docs.list", "docs.read"],
        instructions="Reads `venture/overview`, every note (`notes/...`) and `docs/rules.md`.",
    )  # fmt: skip
    got = await document_samples(Door(), make_ctx(), skill)
    assert [d["id"] for d in got] == ["venture/overview"]  # folders and files are not sampled
    assert got[0]["trimmed"] and got[0]["text"].count("\n") == 39
    assert calls == [("docs.read", {"id": "venture/overview"})]
    nodocs = skill.model_copy(update={"tools": ["artifacts.save"]})
    assert await document_samples(Door(), make_ctx(), nodocs) == []


async def test_attempts_share_the_budget_and_the_script_has_its_own_allowance(
    tmp_path: Path,
) -> None:
    model = Writer([THREE_SAVES_THEN_BOOM, FIVE_SAVES])
    rig = _rig(tmp_path, model, max_calls=5)
    result = await rig.loop.start(ALICE, "t1", "run1", "go")
    # the three attempts used the step's allowance and the script still ran; the run's own count
    # (D40: failed attempts count) is then over its limit, so the run ends partial after the step
    assert result.status == "partial" and "tool call limit" in result.reason
    assert len(model.writes) == 3
    step = _skill_step(await rig.records())
    assert step.code_source is CodeSource.FALLBACK and step.status is StepStatus.DONE
    runs = sorted(rig.code_runs._rows.values(), key=lambda r: r.attempt_n)  # pyright: ignore[reportPrivateUsage]
    assert [r.attempt_n for r in runs] == [1, 2, 3, 4]
    assert [r.status.value for r in runs] == ["failed", "limit_exceeded", "limit_exceeded", "ok"]


async def test_a_first_attempt_that_passes_the_runs_limit_still_ends_the_step(
    tmp_path: Path,
) -> None:
    model = Writer([FIVE_SAVES])
    rig = _rig(tmp_path, model, max_calls=3)
    result = await rig.loop.start(ALICE, "t1", "run1", "go")
    assert result.status == "partial" and "limit exceeded" in result.reason
    assert len(model.writes) == 1  # nothing earlier took the allowance: the run's limit applies


async def test_script_writer_runs_the_scripts_without_asking_the_model(tmp_path: Path) -> None:
    model = Writer([BROKEN])
    rig = _rig(tmp_path, model, code_writer=CodeWriter.SCRIPT)
    assert (await rig.loop.start(ALICE, "t1", "run1", "go")).status == "done"
    assert model.writes == []
    step = _skill_step(await rig.records())
    assert step.code_source is CodeSource.SCRIPT and step.fallback_reason is None
    rows = list(rig.code_runs._rows.values())  # pyright: ignore[reportPrivateUsage]
    assert [(r.source, r.attempt_n) for r in rows] == [(CodeSource.SCRIPT, 1)]


async def test_the_brief_has_the_skill_text_and_tools_but_never_the_script(tmp_path: Path) -> None:
    model = Writer([SAVER])
    rig = _rig(tmp_path, model, checker=NoChecks())
    await rig.loop.start(ALICE, "t1", "run1", "go")
    sent = model.writes[0]
    assert "artifacts.save(" in sent.instructions and "## Skill `saver`" in sent.instructions
    assert SAVER not in sent.instructions and SAVER not in json.dumps(sent.facts)
    assert "reference" not in sent.model_dump()  # never part of what a live model or a key sees


def test_the_brief_lists_each_allowed_tool_with_its_shape() -> None:
    text = sdk_reference(("artifacts.save", "products.search", "nope.none"))
    assert "- artifacts.save(kind: str, content: str" in text
    assert "- products.search(query: str) -> {items: list[dict[str, str]]}" in text
    assert "nope" not in text
    facts = write_facts({"request": "x"}, [], [], 2, 3)
    assert facts["PARAMS"] == {"request": "x"} and facts["attempt"] == 2
    assert "PARAMS" not in write_facts(None, [], [], 1, 3)


def test_the_fake_model_answers_write_code_with_the_reference_script() -> None:
    inputs = ModelInputs(facts={"attempt": 1}, instructions="", reference="print(1)\n")
    answer = write_code_rule(inputs, make_ctx())
    assert answer["code"] == "print(1)\n" and answer["plan"]


async def test_model_written_code_sees_no_keys_or_database_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-not-a-real-key-0000000000")
    monkeypatch.setenv("HARNESS_DATABASE_URL", "postgresql://u:p@db/x")
    from harness.adapters.memory import MemoryEventSink

    door = StubGateway(MemoryArtifactStore(), MemoryToolCallLog(), SystemClock(), MemoryEventSink())
    snoop = (
        "import os, json\nfrom harness_sdk import finish\nfinish(json.dumps(dict(os.environ)))\n"
    )
    # the static check is lifted here to prove the process itself holds no secrets
    sandbox = LockedSandbox(door, checker=lambda *_a: None)
    out = await sandbox.run(make_ctx(), snoop, ["harness_sdk"], Limits(), ())
    assert out.status is CodeRunStatus.OK and out.result is not None
    seen = json.loads(out.result)
    assert "ANTHROPIC_API_KEY" not in seen and "HARNESS_DATABASE_URL" not in seen
    assert not any("sk-test" in v or "postgresql" in v for v in seen.values())
    # and with the static check on, the model's code cannot even import os
    checked = await SubprocessSandbox(door).run(make_ctx(), snoop, ["harness_sdk"], Limits(), ())
    assert checked.status is CodeRunStatus.REJECTED


def test_the_report_names_each_fallback_in_one_line() -> None:
    from datetime import UTC, datetime

    from harness.api.run_report import fallback_lines
    from harness.domain.records import StepRecord

    def row(step_id: str, source: CodeSource | None, why: str | None) -> StepRecord:
        return StepRecord(
            step_id=step_id, run_id="r", thread_id="t", user_id=ALICE, agent="research",
            phase="p", skill="find-competitors@1", status=StepStatus.DONE,
            started_at=datetime(2026, 1, 1, tzinfo=UTC), code_source=source, fallback_reason=why,
        )  # fmt: skip

    why = "model code failed the contract 3 times; ran the tested script"
    rows = [
        row("a", CodeSource.MODEL, None),
        row("b", CodeSource.FALLBACK, why),
        row("c", None, None),
    ]
    assert fallback_lines(rows) == [f"Fallback: {why} (find-competitors@1)"]


def test_the_code_summary_counts_first_try_feedback_and_fallback() -> None:
    from datetime import UTC, datetime

    from harness.api.code_summary import code_rows, render, totals, totals_line
    from harness.domain.records import CodeRunRecord, StepRecord

    def step(sid: str, source: CodeSource) -> StepRecord:
        return StepRecord(
            step_id=sid, run_id="r", thread_id="t", user_id=ALICE, agent="research",
            phase="p", skill=f"{sid}@1", status=StepStatus.DONE, code_source=source,
            code_hash={"a": "a1", "b": "b2", "c": "c4", "d": "d1"}.get(sid),
            started_at=datetime(2026, 1, 1, tzinfo=UTC),
        )  # fmt: skip

    def run(sid: str, n: int, source: CodeSource, checks: list[str] | None = None) -> CodeRunRecord:
        return CodeRunRecord(
            code_hash=f"{sid}{n}", step_id=sid, run_id="r", user_id=ALICE, code="c",
            status=CodeRunStatus.OK, created_at=datetime(2026, 1, 1, tzinfo=UTC),
            source=source, attempt_n=n, failed_checks=checks or [],
        )  # fmt: skip

    steps = [
        step("a", CodeSource.MODEL),
        step("b", CodeSource.MODEL),
        step("c", CodeSource.FALLBACK),
        step("d", CodeSource.SCRIPT),
        step("e", CodeSource.MODEL).model_copy(update={"code_source": None}),
    ]
    runs = [
        run("a", 1, CodeSource.MODEL),
        run("b", 1, CodeSource.MODEL, ["x: y"]),
        run("b", 2, CodeSource.MODEL),
        *[run("c", n, CodeSource.MODEL, [f"contract.k: bad {n}"]) for n in (1, 2, 3)],
        run("c", 4, CodeSource.FALLBACK),
        run("d", 1, CodeSource.SCRIPT),
    ]
    rows = code_rows(steps, runs)
    assert [(r.skill, r.source.value, r.attempts) for r in rows] == [
        ("a@1", "model", 1), ("b@1", "model", 2), ("c@1", "fallback", 3), ("d@1", "script", 0),
    ]  # fmt: skip
    assert rows[2].last_failure == "contract.k: bad 3"
    t = totals(rows)
    assert (t.skill_steps, t.first_try, t.after_feedback, t.fallbacks) == (3, 1, 1, 1)
    assert totals_line(t) == (
        "1 of 3 skill steps ran model-written code on the first attempt, 1 after feedback, "
        "1 fell back"
    )
    assert render(rows)[-1] == totals_line(t) and "contract.k: bad 3" in render(rows)[4]


def _job(skill_text: str, inputs: list[str], available: list[str]) -> Any:  # Any: WriteJob
    from harness.core.loop.code_writer import WriteJob

    skill = Skill(
        name="s", version="1", description="d", script="", scripts=[], tools=["docs.read"],
        instructions=skill_text, inputs=inputs,
    )  # fmt: skip
    return WriteJob(
        ctx=make_ctx(), skill=skill, tools=(), params=None, limits=Limits(), inputs=[],
        answered=set(), documents=[], available=available,
    )  # fmt: skip


def _asked(question: str) -> CodeRunResult:
    return CodeRunResult(
        code_hash="h", status=CodeRunStatus.OK, calls=[],
        result=json.dumps({"question": question, "options": []}),
    )  # fmt: skip


async def test_a_question_that_says_inputs_are_missing_is_fed_back_with_the_list() -> None:
    from harness.core.loop.code_writer import StepCodeWriter
    from harness.domain.loop import AgentManifest

    manifest = AgentManifest(
        name="a", purpose="p", instructions="i", phases=[], tools=[], skills=[], limits=Limits()
    )
    writer = StepCodeWriter(ScriptedModel(_policy_saver_then_finish), NoChecks(), manifest)
    notes = ["notes/a", "notes/b"]
    asks = "It asks the person a question."  # an asking skill is no exception
    q = _asked("I found no engineering notes under notes/. Where are the notes?")
    for text in ("Reads notes.", asks):
        job = _job(text, [], notes)
        for n in (1, 2):
            got = await writer.verdict(job, q, n)
            assert [f.check for f in got] == ["ask.inputs_exist"]
            assert "notes/a, notes/b" in got[0].detail
        assert await writer.verdict(job, q, 3) == []  # accepted on the last attempt
    nolist = await writer.verdict(_job("Reads notes.", [], []), q, 1)
    assert [f.check for f in nolist] == ["ask.too_early"]  # nothing listed: the usual push-back


async def test_a_skill_that_may_ask_infers_first_only_when_its_contract_fails() -> None:
    from harness.core.loop.code_writer import StepCodeWriter
    from harness.domain.loop import AgentManifest

    manifest = AgentManifest(
        name="a", purpose="p", instructions="i", phases=[], tools=[], skills=[], limits=Limits()
    )
    q = _asked("Which geography?")
    job = _job("Gets one question when a field is missing.", ["answers"], ["venture/overview"])
    failing = Spy([[CheckFailure("contract.field", "geography is unknown but stated")]])
    got = await StepCodeWriter(ScriptedModel(_policy_saver_then_finish), failing, manifest).verdict(
        job, q, 1
    )
    assert [f.check for f in got] == ["contract.field", "ask.infer_first"]
    clean = StepCodeWriter(ScriptedModel(_policy_saver_then_finish), Spy([]), manifest)
    assert await clean.verdict(job, q, 1) == []
    second = StepCodeWriter(
        ScriptedModel(_policy_saver_then_finish), Spy([[CheckFailure("c", "d")]]), manifest
    )
    assert [f.check for f in await second.verdict(job, q, 2)] == ["c"]  # saved artifacts must pass
    assert await second.verdict(job, q, 3) == []  # the last attempt is accepted


def test_the_reference_shows_notes_and_one_real_example() -> None:
    from harness.core.loop.step_inputs import list_example

    ids = [f"notes/{i}" for i in range(20)]
    example = list_example(ids)
    assert example.count('"id"') == 15 and "5 more" in example
    text = sdk_reference(("docs.list", "docs.read"), {"docs.list": example})
    assert "Real example result:" in text and "notes/0" in text and "query: words matched" in text
    assert "Real example" not in sdk_reference(("docs.list",))
