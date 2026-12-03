"""REF3: skills record which inputs an artifact came from; the tracker follows exactly that."""

from __future__ import annotations

import io
import json
import sys
from pathlib import Path

from tests.support import T0, make_ctx
from tests.unit.wp17.test_research_skills_b import run_skill as run_research_skill

from harness.adapters.memory import MemoryArtifactStore
from harness.adapters.tools.forms import FormsFill
from harness.adapters.tools.world import FixtureWorld
from harness.domain.tools import FormIn
from harness.domain.types import EntityRef

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "scripts"))
from tests.unit.wp25.test_demo_and_record import demo  # noqa: E402

FIXTURES = Path(__file__).resolve().parents[3] / "fixtures"


class Clock:
    def now(self):  # type: ignore[no-untyped-def]  # test double
        return T0


async def test_demo_stale_set_is_exactly_invention_ones_lineage() -> None:
    got = await demo.story(demo.build_model, io.StringIO())
    # INV-1's two forms, packet, claim chart (feature-matrix) and recommendation
    assert got.stale_kinds == ["counsel_packet", "feature-matrix", "form", "recommendations"]
    assert len(got.stale) == 5
    # INV-4's packet is still current and is not among the stale
    assert got.untouched and not set(got.untouched) & set(got.stale)


async def test_untouched_path_invention_four_artifacts_stay_current() -> None:
    got = await demo.story(demo.build_model, io.StringIO())
    # INV-4's own forms and packet are all still current
    own = [x for x in got.by_invention["INV-4"] if x.split(":")[0] in ("form", "counsel_packet")]
    assert len(own) == 3 and {x.split(":")[1] for x in own} == {"current"}
    # INV-1's old forms and packet are the stale ones
    stale_own = [x for x in got.by_invention["INV-1"] if x.endswith(":stale")]
    assert sorted(x.split(":")[0] for x in stale_own) == [
        "counsel_packet", "feature-matrix", "form", "form", "recommendations",
    ]  # fmt: skip


async def test_forms_record_their_invention_as_an_input() -> None:
    store = MemoryArtifactStore()
    ctx = make_ctx(agent="patent")
    tool = FormsFill(FixtureWorld(FIXTURES), store, Clock())  # type: ignore[arg-type]
    template = sorted(p.stem for p in (FIXTURES / "templates").glob("*.json"))[0]
    out = await tool.handle(ctx, FormIn(form=f"{template}:INV-4", fields={}))
    row = await store.get(ctx.user_id, out.form_id)
    assert row is not None and row.inputs == [EntityRef(id="INV-4")]
    bare = await tool.handle(ctx, FormIn(form=template, fields={}))
    plain = await store.get(ctx.user_id, bare.form_id)
    assert plain is not None and plain.inputs == []  # no invention named: nothing invented


async def test_competitor_matrix_records_the_results_it_read() -> None:
    result = await run_research_skill("build-competitor-matrix")
    store: MemoryArtifactStore = result["_store"]
    rows = await store.list_for_user(make_ctx(agent="research").user_id)
    row = next(r for r in rows if r.kind == "competitor-matrix")
    sources = {s["result_id"] for s in json.loads(row.content)["sources"]}
    assert {r.id for r in row.inputs} == sources and sources
    assert all(isinstance(r, EntityRef) for r in row.inputs)
