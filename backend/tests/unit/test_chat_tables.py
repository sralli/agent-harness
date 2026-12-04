"""REF16: the recommendation table carries sources, missing information and concerns."""

from __future__ import annotations

import json
from typing import Any

import pytest
from tests.support import ALICE, T0

from harness.adapters.memory import MemoryArtifactStore
from harness.api.chat_tables import recommendation_table
from harness.domain.records import ArtifactRecord

REC: dict[str, Any] = {  # Any: JSON fixture
    "candidate": "INV-2",
    "action": "more_evidence",
    "closest_family": "FAM-9",
    "features_close": 1,
    "features_total": 3,
    "cites": ["notes/inv-2@1", "pat/US1@abc"],
    "tradeoffs": [
        "gain: a complete picture (detail not written down: the antenna, the bias)",
        "cost: a delay while evidence is gathered; nothing is sent meanwhile",
    ],
    "would_change_if": ["the missing details are supplied"],
}


async def table(rec: dict[str, Any], **top: Any) -> dict[str, Any]:  # Any: JSON fixture
    store = MemoryArtifactStore()
    content = json.dumps({"recommendations": [rec], **top})
    await store.save(
        ArtifactRecord(
            artifact_id="rec", version=1, kind="recommendations", user_id=ALICE,
            content=content, content_hash="h", created_at=T0,
        )
    )  # fmt: skip
    out = await recommendation_table(store, ALICE, ["rec@1"])
    assert out is not None
    return out


@pytest.mark.asyncio
async def test_row_carries_sources_missing_information_and_concerns() -> None:
    out = await table(REC, unverified_publications=["pat/US2"])
    assert out["columns"][3:6] == ["Sources", "Missing information", "Concerns"]
    cells = out["rows"][0]["cells"]
    assert len(cells) == len(out["columns"])
    chips = cells[3]["chips"]
    assert [c["sourceId"] for c in chips] == ["notes/inv-2", "pat/US1"]
    assert not any(c["research"] for c in chips)
    assert cells[4]["items"] == [
        "the antenna",
        "the bias",
        "Publication not fetched: pat/US2",
    ]
    assert cells[5]["items"] == ["a delay while evidence is gathered; nothing is sent meanwhile"]


@pytest.mark.asyncio
async def test_research_refs_show_as_research_chips_and_are_optional() -> None:
    plain = await table({**REC, "cites": []})
    assert plain["rows"][0]["cells"][3] == {"state": "unknown"}
    out = await table({**REC, "research_refs": ["pages/x@2", {"id": "pages/y@1"}]})
    chips = out["rows"][0]["cells"][3]["chips"]
    got = [(c["sourceId"], c["research"]) for c in chips[2:]]
    assert got == [("pages/x", True), ("pages/y", True)]
    assert chips[2]["label"] == "pages/x v2"
