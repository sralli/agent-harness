"""WP09 acceptance tests: step reuse, replay mismatch, clean recordings, mocked Claude."""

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
from harness.core.models import FakeEngine, ModelSwitch, RuleRegistry
from harness.domain.decisions import RouteDecision
from harness.domain.errors import NotFound, ReplayMismatch
from harness.domain.results import ModelInputs
from harness.domain.types import Purpose

SECRET_PATTERN = re.compile(r"sk-ant-[A-Za-z0-9_-]{20,}|sk-[A-Za-z0-9]{32,}")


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


def _switch(rule: _CountingRule, store: MemoryModelCallStore) -> ModelSwitch:
    registry = RuleRegistry()
    registry.register(Purpose.ROUTE, rule)
    return ModelSwitch(FakeEngine(registry), store, _Clock(), "fake", "fake")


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
            Purpose.SUMMARIZE, _inputs(), RouteDecision, make_ctx()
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


def test_recordings_never_contain_an_api_key(tmp_path: Path) -> None:
    store = RecordingStore(tmp_path)
    store.write("k1", {"output": {"agent": "research"}})
    with pytest.raises(UnsafeRecording):
        store.write("k2", {"output": {"reason": "sk-ant-" + "a" * 30}})
    for f in tmp_path.glob("*.json"):
        assert not SECRET_PATTERN.search(f.read_text())
    assert not (tmp_path / "k2.json").exists()


class _FakeChat:
    def __init__(self, model: str, log: list[str]) -> None:
        self.model, self.log = model, log

    def with_structured_output(self, schema: type[BaseModel]) -> "_FakeChat":
        self.schema = schema
        return self

    async def ainvoke(self, messages: list[tuple[str, str]]) -> Any:
        self.log.append(self.model)
        if hasattr(self, "schema"):
            return self.schema.model_validate({"agent": "patent", "reason": "mock"})
        return type("R", (), {"content": "be careful"})()


async def test_claude_adapter_with_mocked_client_picks_models() -> None:
    log: list[str] = []
    claude = ClaudeModel(lambda m: _FakeChat(m, log))
    out = await claude.decide(Purpose.ROUTE, _inputs(), RouteDecision, make_ctx())
    assert out.agent == "patent"
    await claude.decide(Purpose.NEXT_ACTION, _inputs(), RouteDecision, make_ctx())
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
