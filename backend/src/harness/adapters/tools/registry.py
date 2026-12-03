"""Builds the toolbox: every tool in the catalog except `packets.request_send`.

`packets.request_send` is the gateway's job (approval, send ledger, mock firm), not a fixture tool.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from harness.adapters.tools.base import FaultSwitches, FixtureToolbox, ToolHandler
from harness.adapters.tools.forms import FormsFill, FormsValidate
from harness.adapters.tools.packets import PacketsBuild
from harness.adapters.tools.read_tools import (
    CompaniesResolve,
    DocsList,
    DocsRead,
    PagesFetch,
    PatentsFamily,
    PatentsFetch,
    PatentsSearch,
    ProductsSearch,
    RowSearch,
)
from harness.adapters.tools.world import FixtureWorld
from harness.adapters.tools.write_tools import ArtifactsGet, ArtifactsSave, EvidenceExcerpt
from harness.ports import ArtifactStore, Clock


def build_toolbox(
    fixtures_root: Path, artifacts: ArtifactStore, clock: Clock, faults: FaultSwitches | None = None
) -> FixtureToolbox:
    world = FixtureWorld(fixtures_root)
    handlers: list[ToolHandler[Any, Any]] = [  # Any: handlers differ in input and output model
        DocsList(world),
        DocsRead(world),
        ProductsSearch(world),
        PagesFetch(world),
        CompaniesResolve(),
        RowSearch(world, "reviews.query", "reviews", "reviews"),
        RowSearch(world, "keywords.query", "keywords", "keywords"),
        PatentsSearch(world),
        PatentsFetch(world),
        PatentsFamily(world),
        EvidenceExcerpt(world),
        ArtifactsSave(artifacts, clock),
        ArtifactsGet(artifacts),
        FormsFill(world, artifacts, clock),
        FormsValidate(world, artifacts),
        PacketsBuild(world, artifacts, clock),
    ]
    return FixtureToolbox(handlers, faults or FaultSwitches())
