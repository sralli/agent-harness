"""REF24: a read the run already made is answered from the run's log, whichever step asks."""

from typing import Any

from tests.support import ALICE, BOB, make_ctx
from tests.unit.test_gateway import Counter, build

from harness.domain.context import StepContext
from harness.domain.types import ToolOutcome

PAGE = {"url": "https://a.example/p"}


class Excerpts(Counter):
    async def __call__(self, ctx: StepContext, args: dict[str, Any]) -> dict[str, Any]:
        self.calls += 1
        return {"excerpt_id": f"exc_{self.calls}"}


class Artifacts(Counter):
    async def __call__(self, ctx: StepContext, args: dict[str, Any]) -> dict[str, Any]:
        self.calls += 1
        return {"artifact_id": "a", "version": self.calls, "kind": "k", "content": "c"}


async def test_a_read_in_a_later_step_is_served_from_the_run_log() -> None:
    h = Counter()
    gw, log, _ = build(h, "products.search")
    first = await gw.call(make_ctx(step_id="r1-s0"), "products.search", {"query": "radar"})
    later = await gw.call(make_ctx(step_id="r1-s5"), "products.search", {"query": "radar"})
    assert h.calls == 1
    assert later.call_key == first.call_key and later.data == first.data
    assert len(await log.list_for_run(ALICE, "r1")) == 1  # nothing new was logged or charged
    other_args = await gw.call(make_ctx(step_id="r1-s5"), "products.search", {"query": "other"})
    assert h.calls == 2 and other_args.call_key != first.call_key


async def test_a_failed_fetch_is_asked_once_per_run_and_stays_visible() -> None:
    h = Counter("fail")
    gw, log, _ = build(h, "pages.fetch")
    results = [await gw.call(make_ctx(step_id=f"r1-s{n}"), "pages.fetch", PAGE) for n in range(3)]
    assert h.calls == 3  # the door's own two retries; later steps do not ask the page again
    assert {r.outcome for r in results} == {ToolOutcome.FAILED}
    assert [r.outcome for r in await log.list_for_run(ALICE, "r1")] == [ToolOutcome.FAILED]


async def test_a_write_keeps_its_own_key_in_every_step() -> None:
    h = Excerpts()
    gw, log, _ = build(h, "evidence.excerpt")
    args = {"source_id": "s", "quote": "t"}
    await gw.call(make_ctx(step_id="r1-s0"), "evidence.excerpt", args)
    await gw.call(make_ctx(step_id="r1-s1"), "evidence.excerpt", args)
    assert h.calls == 2 and len(await log.list_for_run(ALICE, "r1")) == 2


async def test_an_artifact_read_is_never_reused_because_a_step_may_have_saved_a_newer_one() -> None:
    h = Artifacts()
    gw, _, _ = build(h, "artifacts.get")
    await gw.call(make_ctx(step_id="r1-s0"), "artifacts.get", {"artifact_id": "a"})
    await gw.call(make_ctx(step_id="r1-s1"), "artifacts.get", {"artifact_id": "a"})
    assert h.calls == 2


async def test_another_run_or_another_user_never_shares_a_result() -> None:
    h = Counter()
    gw, _, _ = build(h, "products.search")
    args = {"query": "radar"}
    await gw.call(make_ctx(run_id="r1"), "products.search", args)
    await gw.call(make_ctx(run_id="r2"), "products.search", args)
    await gw.call(make_ctx(user=BOB, run_id="r1"), "products.search", args)
    assert h.calls == 3


async def test_a_rerun_after_a_crash_still_reuses_its_own_logged_result() -> None:
    h = Counter()
    gw, log, sources = build(h, "products.search")
    ctx = make_ctx(step_id="r1-s0")
    await gw.call(ctx, "products.search", {"query": "radar"})
    again, _, _ = build(Counter(), "products.search")  # a new door over a new log would re-run;
    same_log = type(gw)(
        {"products.search": h},
        log,
        gw._budget,
        sources,
        gw._clock,
        agents=gw._agents,  # pyright: ignore[reportPrivateUsage]
    )
    result = await same_log.call(ctx, "products.search", {"query": "radar"})
    assert h.calls == 1 and result.outcome is ToolOutcome.OK and again is not None
