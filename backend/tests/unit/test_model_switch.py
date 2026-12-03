"""WP09 acceptance tests: step reuse, replay mismatch, clean recordings, mocked Claude."""

import importlib.util
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel
from tests.support import make_ctx

from harness.adapters.memory import MemoryModelCallStore
from harness.adapters.models import (
    ClaudeModel,
    MissingApiKey,
    RecordingModel,
    RecordingStore,
    ReplayModel,
    UnsafeRecording,
)
from harness.adapters.models.claude import HAIKU, SONNET, anthropic_client_factory
from harness.adapters.postgres import Database, PgModelCallStore
from harness.core.models import DuplicateRule, FakeEngine, ModelSwitch, RuleRegistry, SchemaMismatch
from harness.domain.decisions import NextActionDecision, RouteDecision, SummarizeOut
from harness.domain.errors import NotFound, ReplayMismatch
from harness.domain.keys import model_call_key
from harness.domain.results import ModelInputs
from harness.domain.types import Purpose
from harness.ports import ModelCallStore


class _Clock:
    def now(self) -> datetime:
        return datetime(2026, 1, 1, tzinfo=UTC)


class _CountingRule:
    def __init__(self) -> None:
        self.calls = 0

    def __call__(self, inputs: ModelInputs, ctx: Any) -> dict[str, Any]:
        self.calls += 1
        return {"agent": "research", "reason": f"call {self.calls}"}


def _inputs(msg: str = "hello") -> ModelInputs:
    return ModelInputs(facts={"message": msg}, instructions="")


def _switch(rule: _CountingRule, store: ModelCallStore) -> ModelSwitch:
    registry = RuleRegistry()
    registry.register(Purpose.ROUTE, rule)
    return ModelSwitch(FakeEngine(registry), store, _Clock(), "fake", lambda _p: "fake")


async def test_rerun_of_crashed_step_returns_identical_recorded_answer() -> None:
    rule, store = _CountingRule(), MemoryModelCallStore()
    first = await _switch(rule, store).decide(Purpose.ROUTE, _inputs(), RouteDecision, make_ctx())
    # "restart": a new switch over the same store; same step and attempt
    again = await _switch(rule, store).decide(Purpose.ROUTE, _inputs(), RouteDecision, make_ctx())
    assert again == first
    assert rule.calls == 1


async def test_deliberate_retry_asks_again() -> None:
    rule, store = _CountingRule(), MemoryModelCallStore()
    sw = _switch(rule, store)
    await sw.decide(Purpose.ROUTE, _inputs(), RouteDecision, make_ctx())
    await sw.decide(Purpose.ROUTE, _inputs(), RouteDecision, make_ctx(attempt=2))
    assert rule.calls == 2


async def test_unregistered_purpose_fails_loudly() -> None:
    with pytest.raises(NotFound):
        await FakeEngine(RuleRegistry()).decide(
            Purpose.SUMMARIZE, _inputs(), SummarizeOut, make_ctx()
        )


async def test_replay_with_changed_input_fails_loudly(tmp_path: Path) -> None:
    store = RecordingStore(tmp_path)
    live = RecordingModel(_switch_port(), store)
    await live.decide(Purpose.ROUTE, _inputs("a"), RouteDecision, make_ctx())
    replay = ReplayModel(store)
    ok = await replay.decide(Purpose.ROUTE, _inputs("a"), RouteDecision, make_ctx())
    assert ok.agent == "research"
    with pytest.raises(ReplayMismatch):
        await replay.decide(Purpose.ROUTE, _inputs("changed"), RouteDecision, make_ctx())


def _switch_port() -> FakeEngine:
    registry = RuleRegistry()
    registry.register(Purpose.ROUTE, _CountingRule())
    return FakeEngine(registry)


def test_write_guard_refuses_key_shaped_content(tmp_path: Path) -> None:
    store = RecordingStore(tmp_path)
    store.write("k1", {"output": {"agent": "research"}})
    with pytest.raises(UnsafeRecording):
        store.write("k2", {"output": {"reason": "sk-ant-" + "a" * 30}})
    assert not (tmp_path / "k2.json").exists()


def _secret_patterns() -> dict[str, re.Pattern[str]]:
    path = Path(__file__).resolve().parents[3] / "scripts" / "secret_scan.py"
    spec = importlib.util.spec_from_file_location("secret_scan_for_test", path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    patterns: dict[str, re.Pattern[str]] = mod.PATTERNS
    return patterns


async def test_recordings_never_contain_an_api_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-" + "Z9" * 20)
    log: list[str] = []
    live = RecordingModel(ClaudeModel(lambda m: _FakeChat(m, log)), RecordingStore(tmp_path))
    await live.decide(Purpose.ROUTE, _inputs(), RouteDecision, make_ctx())
    await live.decide(Purpose.NEXT_ACTION, _inputs(), NextActionDecision, make_ctx())
    files = list(tmp_path.glob("*.json"))
    assert len(files) == 2
    for f in files:
        text = f.read_text()
        for name, pattern in _secret_patterns().items():
            assert not pattern.search(text), f"{name} found in {f.name}"
        assert "Z9Z9" not in text


class _FakeChat:
    def __init__(self, model: str, log: list[str]) -> None:
        self.model, self.log = model, log

    def with_structured_output(self, schema: type[BaseModel], **_: Any) -> "_FakeChat":
        self.schema = schema
        return self

    async def ainvoke(self, messages: list[tuple[str, str]]) -> Any:
        self.log.append(self.model)
        if hasattr(self, "schema"):
            if self.schema is NextActionDecision:
                return self.schema.model_validate(
                    {"action": {"kind": "finish_phase", "phase": "work"}}
                )
            return self.schema.model_validate({"agent": "patent", "reason": "mock"})
        return type("R", (), {"content": "be careful"})()


async def test_claude_adapter_with_mocked_client_picks_models() -> None:
    log: list[str] = []
    claude = ClaudeModel(lambda m: _FakeChat(m, log))
    out = await claude.decide(Purpose.ROUTE, _inputs(), RouteDecision, make_ctx())
    assert out.agent == "patent"
    await claude.decide(Purpose.NEXT_ACTION, _inputs(), NextActionDecision, make_ctx())
    assert log == [HAIKU, SONNET]


async def test_advisor_is_off_by_default_and_opt_in() -> None:
    log: list[str] = []
    await ClaudeModel(lambda m: _FakeChat(m, log)).decide(
        Purpose.ROUTE, _inputs(), RouteDecision, make_ctx()
    )
    assert log == [HAIKU]
    log.clear()
    await ClaudeModel(lambda m: _FakeChat(m, log), advisor_model="adv").decide(
        Purpose.ROUTE, _inputs(), RouteDecision, make_ctx()
    )
    assert log == ["adv", HAIKU]


def test_missing_key_raises_typed_error_and_key_only_from_env() -> None:
    with pytest.raises(MissingApiKey):
        anthropic_client_factory({})(SONNET)


async def test_switch_rejects_schema_that_does_not_match_the_purpose() -> None:
    store = MemoryModelCallStore()
    with pytest.raises(SchemaMismatch):
        await _switch(_CountingRule(), store).decide(
            Purpose.NEXT_ACTION, _inputs(), RouteDecision, make_ctx()
        )
    assert await store.get(make_ctx().user_id, "anything") is None


async def test_live_records_the_model_that_answered() -> None:
    store = MemoryModelCallStore()
    log: list[str] = []
    sw = ModelSwitch(
        ClaudeModel(lambda m: _FakeChat(m, log)), store, _Clock(), "live", ClaudeModel.model_for
    )
    await sw.decide(Purpose.ROUTE, _inputs(), RouteDecision, make_ctx())
    await sw.decide(Purpose.NEXT_ACTION, _inputs(), NextActionDecision, make_ctx())
    route = await store.get(
        make_ctx().user_id, model_call_key(make_ctx(), Purpose.ROUTE, _inputs())
    )
    nxt = await store.get(
        make_ctx().user_id, model_call_key(make_ctx(), Purpose.NEXT_ACTION, _inputs())
    )
    assert route and route.model == HAIKU
    assert nxt and nxt.model == SONNET


@pytest.mark.db
async def test_crash_rerun_reuses_answer_from_postgres(database_url: str) -> None:
    rule = _CountingRule()
    first = await _switch(rule, PgModelCallStore(Database(database_url))).decide(
        Purpose.ROUTE, _inputs(), RouteDecision, make_ctx()
    )
    # fresh switch and fresh store over the same database: only Postgres survived the crash
    again = await _switch(rule, PgModelCallStore(Database(database_url))).decide(
        Purpose.ROUTE, _inputs(), RouteDecision, make_ctx()
    )
    assert again == first
    assert rule.calls == 1


def test_duplicate_rule_raises_typed_error() -> None:
    registry = RuleRegistry()
    registry.register(Purpose.ROUTE, _CountingRule())
    with pytest.raises(DuplicateRule):
        registry.register(Purpose.ROUTE, _CountingRule())


async def test_malformed_recording_is_a_replay_mismatch(tmp_path: Path) -> None:
    key = model_call_key(make_ctx(), Purpose.ROUTE, _inputs())
    (tmp_path / f"{key}.json").write_text("{not json")
    with pytest.raises(ReplayMismatch):
        await ReplayModel(RecordingStore(tmp_path)).decide(
            Purpose.ROUTE, _inputs(), RouteDecision, make_ctx()
        )


def test_prose_mentioning_api_key_is_not_blocked(tmp_path: Path) -> None:
    RecordingStore(tmp_path).write("k", {"output": {"reason": "set your API key first"}})
    assert (tmp_path / "k.json").exists()
