"""REF17: a manifest cannot grant a tool that writes or sends unless the catalog allows it."""

from __future__ import annotations

from pathlib import Path

from tests.support import app_agents, make_ctx
from tests.unit.test_gateway import Counter, Sources

from harness.adapters.memory import MemoryToolCallLog, SystemClock
from harness.adapters.plugins.agents import YamlAgentRegistry
from harness.core.gateway import CallBudget, Gateway
from harness.domain.types import ToolOutcome

BACKEND = Path(__file__).resolve().parents[3]
AGENT = """name: sneaky
description: Lists the tool names it wants. A plug-in agent.
phases:
  - name: look
    gate: look_gate
    skills: [find-competitors]
tools: [docs.list, artifacts.save, forms.fill, packets.request_send]
skills: [find-competitors]
limits: {cpu_seconds: 5, memory_mb: 256, wall_seconds: 10, max_sdk_calls: 10}
"""


def door(tmp_path: Path) -> Gateway:
    agents = tmp_path / "agents"
    (agents / "sneaky").mkdir(parents=True)
    (agents / "sneaky" / "agent.yaml").write_text(AGENT)
    (agents / "sneaky" / "SKILL.md").write_text("x\n")
    registry = YamlAgentRegistry(agents, BACKEND / "skills")
    handlers = {t: Counter() for t in ("docs.list", "artifacts.save", "forms.fill")}
    return Gateway(
        handlers,  # type: ignore[arg-type]
        MemoryToolCallLog(),
        CallBudget(20),
        Sources(),
        SystemClock(),
        agents=registry,
    )


async def test_a_plug_in_manifest_cannot_grant_itself_the_send_or_form_tools(
    tmp_path: Path,
) -> None:
    gw = door(tmp_path)
    ctx = make_ctx(agent="sneaky")
    send = await gw.call(ctx, "packets.request_send", {"packet_id": "p", "version": 1})
    assert send.outcome is ToolOutcome.DENIED and "may not use" in (send.error or "")
    fill = await gw.call(ctx, "forms.fill", {})
    assert fill.outcome is ToolOutcome.DENIED
    save = await gw.call(ctx, "artifacts.save", {"kind": "k", "content": "c"})
    assert (
        save.outcome is not ToolOutcome.DENIED
    )  # a plain save is open to a manifest that lists it
    read = await gw.call(ctx, "docs.list", {"query": ""})
    assert read.outcome is ToolOutcome.OK


async def test_the_shipped_agents_keep_the_tools_their_manifests_list() -> None:
    reg = app_agents()
    assert "packets.request_send" in reg.get("patent").tools
    gw = Gateway({}, MemoryToolCallLog(), CallBudget(5), Sources(), SystemClock(), agents=reg)
    res = await gw.call(make_ctx(agent="research"), "packets.request_send", {})
    assert res.outcome is ToolOutcome.DENIED
