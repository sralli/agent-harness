"""Every adapter implements its whole Protocol: same public methods, same parameter names."""

import inspect
from typing import Any

import pytest

from harness import ports
from harness.adapters import memory, memory_threads, postgres, postgres_threads
from harness.adapters.fake_model import FakeModel
from harness.adapters.recording_model import RecordingModel
from harness.adapters.skills_dir import FilesystemSkills
from harness.adapters.stub_gateway import StubGateway
from harness.adapters.subprocess_sandbox import SubprocessSandbox
from harness.adapters.tools import FixtureToolbox

PAIRS: list[tuple[type[Any], type[Any]]] = [  # Any: classes are compared by name only
    (ports.RunStore, memory.MemoryRunStore),
    (ports.RunStore, postgres.PgRunStore),
    (ports.StepStore, memory.MemoryStepStore),
    (ports.StepStore, postgres.PgStepStore),
    (ports.CodeRunStore, memory.MemoryCodeRunStore),
    (ports.CodeRunStore, postgres.PgCodeRunStore),
    (ports.ToolCallLog, memory.MemoryToolCallLog),
    (ports.ToolCallLog, postgres.PgToolCallLog),
    (ports.ModelCallStore, memory.MemoryModelCallStore),
    (ports.ModelCallStore, postgres.PgModelCallStore),
    (ports.ArtifactStore, memory.MemoryArtifactStore),
    (ports.ArtifactStore, postgres.PgArtifactStore),
    (ports.CollectionVersionStore, memory.MemoryCollectionVersionStore),
    (ports.CollectionVersionStore, postgres.PgCollectionVersionStore),
    (ports.SubtaskStore, memory.MemorySubtaskStore),
    (ports.SubtaskStore, postgres.PgSubtaskStore),
    (ports.ApprovalStore, memory.MemoryApprovalStore),
    (ports.ApprovalStore, postgres.PgApprovalStore),
    (ports.SendLedger, memory.MemorySendLedger),
    (ports.SendLedger, postgres.PgSendLedger),
    (ports.CheckpointStore, memory.MemoryCheckpointStore),
    (ports.CheckpointStore, postgres.PgCheckpointStore),
    (ports.EvidenceStore, memory.MemoryEvidenceStore),
    (ports.EvidenceStore, postgres.PgEvidenceStore),
    (ports.SourceStore, memory.MemoryEvidenceStore),
    (ports.SourceStore, postgres.PgEvidenceStore),
    (ports.ThreadStore, memory_threads.MemoryThreads),
    (ports.ThreadStore, postgres_threads.PgThreads),
    (ports.TurnStore, memory_threads.MemoryTurns),
    (ports.TurnStore, postgres_threads.PgTurns),
    (ports.EventSink, memory.MemoryEventSink),
    (ports.DeliveryPort, memory.MemoryDelivery),
    (ports.AgentRegistry, memory.MemoryAgents),
    (ports.Clock, memory.SystemClock),
    (ports.IdFactory, memory.UuidIds),
    (ports.ModelPort, FakeModel),
    (ports.ModelPort, RecordingModel),
    (ports.SkillsPort, FilesystemSkills),
    (ports.ToolPort, StubGateway),
    (ports.SandboxPort, SubprocessSandbox),
    (ports.ToolBackend, FixtureToolbox),
]


def _public(cls: type[Any]) -> dict[str, inspect.Signature]:  # Any: see PAIRS
    return {
        n: inspect.signature(f)
        for n, f in inspect.getmembers(cls, inspect.isfunction)
        if not n.startswith("_")
    }


@pytest.mark.parametrize(("protocol", "adapter"), PAIRS, ids=lambda c: c.__name__)
def test_adapter_implements_the_whole_protocol(protocol: type[Any], adapter: type[Any]) -> None:
    want, have = _public(protocol), _public(adapter)
    assert set(want) <= set(have), f"missing: {set(want) - set(have)}"
    for name, sig in want.items():
        wanted = [p for p in sig.parameters if p != "self"]
        got = [p for p in have[name].parameters if p != "self"]
        assert got == wanted, f"{adapter.__name__}.{name}: {got} != {wanted}"
        assert inspect.iscoroutinefunction(getattr(adapter, name)) == inspect.iscoroutinefunction(
            getattr(protocol, name)
        ), f"{adapter.__name__}.{name}: sync/async differs"


def test_every_protocol_is_covered_by_an_adapter() -> None:
    covered = {p for p, _ in PAIRS}
    assert covered == {getattr(ports, n) for n in ports.__all__}
