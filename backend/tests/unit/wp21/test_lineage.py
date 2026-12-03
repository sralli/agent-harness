"""REF3: skills record which inputs an artifact came from; the tracker follows exactly that."""

from __future__ import annotations

import io
import json
import sys
from pathlib import Path

from tests.support import make_ctx
from tests.unit.wp17.test_research_skills_b import run_skill as run_research_skill

from harness.adapters.memory import MemoryArtifactStore
from harness.adapters.tools.forms import FormsFill
from harness.adapters.tools.world import FixtureWorld
from harness.domain.tools import FormIn

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "scripts"))
from tests.unit.wp25.test_demo_and_record import demo  # noqa: E402

FIXTURES = Path(__file__).resolve().parents[3] / "fixtures"


async def test_demo_stale_set_is_exactly_invention_ones_lineage() -> None:
    got = await demo.story(demo.build_model, io.StringIO())
    # INV-1: two forms, packet, claim chart, recommendation. Nothing of INV-4's is stale.
    assert len(got.stale) == 5
    assert got.untouched and not (set(got.untouched) & set(got.stale))


async def test_untouched_path_forms_and_packets_of_other_inventions_stay_current() -> None:
    text = io.StringIO()
    await demo.story(demo.build_model, text)
    out = text.getvalue()
    stale_lines = out.split("STALE:")[1].split("CANCELLED")[0]
    assert stale_lines.count("form art_") == 2  # INV-1's two forms, not INV-4's
    assert "UNTOUCHED: art_" in out and "current" in out.split("UNTOUCHED:")[1].splitlines()[0]


async def test_forms_record_their_invention_as_an_input() -> None:
    store = MemoryArtifactStore()
    tool = FormsFill(FixtureWorld(FIXTURES), store, _Clock())
    template = sorted(p.stem for p in (FIXTURES / "templates").glob("*.json"))[0]
    out = await tool.handle(make_ctx(agent="patent"), FormIn(form=f"{template}:INV-4", fields={}))
    row = await store.get(make_ctx(agent="patent").user_id, out.form_id)
    assert row is not None and [r.id for r in row.inputs] == ["INV-4"]
    bare = await tool.handle(make_ctx(agent="patent"), FormIn(form=template, fields={}))
    plain = await store.get(make_ctx(agent="patent").user_id, bare.form_id)
    assert plain is not None and plain.inputs == []  # no invention named: nothing invented


async def test_competitor_matrix_records_the_pages_it_read() -> None:
    result = await run_research_skill("build-competitor-matrix")
    store = result["_store"]
    row = next(
        r for r in await store.list_for_user(any_user(store)) if r.kind == "competitor-matrix"
    )
    ids = {r.id for r in row.inputs}
    sources = {s["result_id"] for s in json.loads(row.content)["sources"]}
    assert ids == sources and ids


def any_user(store: MemoryArtifactStore) -> object:
    return make_ctx(agent="research").user_id


class _Clock:
    def now(self):  # type: ignore[no-untyped-def]
        from tests.support import T0

        return T0
