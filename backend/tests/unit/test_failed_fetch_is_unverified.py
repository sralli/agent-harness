"""TRAPS.md T03: the page that fails to fetch (fixtures/competitors/quillon_product.json)."""

from __future__ import annotations

from tests.support import make_ctx
from tests.unit.wp08.conftest import FIXTURES

from harness.adapters.memory import MemoryArtifactStore, SystemClock
from harness.adapters.tools import build_toolbox
from harness.adapters.tools.world import page_source_id
from harness.domain.types import ToolOutcome

URL = "https://quillonpresence.example/product"


async def test_failed_fetch_is_unverified() -> None:
    box = build_toolbox(FIXTURES, MemoryArtifactStore(), SystemClock())
    ctx = make_ctx(agent="research")
    fetched = await box.call(ctx, "pages.fetch", {"url": URL})
    assert fetched.outcome is ToolOutcome.FAILED and "503" in (fetched.error or "")
    assert fetched.data == {}  # no text, no source id: nothing to cite
    excerpt = await box.call(
        ctx, "evidence.excerpt", {"source_id": page_source_id(URL), "quote": "anything"}
    )
    assert excerpt.outcome is ToolOutcome.FAILED
