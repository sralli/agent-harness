import assert from "node:assert/strict";
import { test } from "node:test";
import { TrackerController, type TrackerSource } from "../controller";
import { activity, compareVersions, fromHistory, outputs, reduceTracker, stepList, whyFor, type TrackerEvent, type TrackerState } from "../model";

const step = (id: string, seq: number, status: string, extra: Record<string, unknown> = {}) => ({
  step_id: id, seq, status, phase: "synthesize", agent: "research", skill: "build-matrix@1", blocker: null,
  input_versions: [], outputs: [], next_action: null, code_hash: null, parent_step_id: null, subtask_id: null, ...extra,
});
const delta = (s: unknown): TrackerEvent => ({ type: "STATE_DELTA", delta: [{ op: "replace", path: `/steps/x`, value: s }] });

class FakeSource implements TrackerSource {
  listener: ((e: TrackerEvent) => void) | null = null;
  order: string[] = [];
  historySteps: Record<string, unknown> = {};
  async history() { this.order.push("history"); return { steps: this.historySteps }; }
  subscribe(_run: string, on: (e: TrackerEvent) => void) { this.order.push("subscribe"); this.listener = on; return () => { this.listener = null; }; }
}

const view = (s: TrackerState) => ({ steps: stepList(s), outputs: outputs(s), lanes: activity(s).lanes, skill: activity(s).currentSkill });

test("a run's tracker after reload matches the one seen live", async () => {
  const src = new FakeSource();
  const c = new TrackerController(src);
  await c.start("r1");
  const events: TrackerEvent[] = [
    { type: "STATE_SNAPSHOT", snapshot: { steps: {} } },
    delta(step("s1", 1, "running", { skill: "find-competitors@1" })),
    delta(step("s1", 2, "done", { skill: "find-competitors@1", outputs: [{ id: "matrix", version: 1 }] })),
    delta(step("sub1", 3, "done", { subtask_id: "t1", parent_step_id: "s1", skill: "check-pages@1" })),
    delta(step("s2", 4, "blocked", { blocker: "needs geography", outputs: [{ id: "form", version: 1 }] })),
    { type: "CUSTOM", name: "artifact.saved", value: { artifact_id: "matrix", version: 1, kind: "matrix", title: "Competitor matrix" } },
  ];
  events.forEach((e) => src.listener?.(e));
  const live = c.snapshot;
  // Reload: history is the saved step rows, newest per step.
  const reloaded = fromHistory({ steps: { s1: step("s1", 2, "done", { skill: "find-competitors@1", outputs: [{ id: "matrix", version: 1 }] }),
    sub1: step("sub1", 3, "done", { subtask_id: "t1", parent_step_id: "s1", skill: "check-pages@1" }),
    s2: step("s2", 4, "blocked", { blocker: "needs geography", outputs: [{ id: "form", version: 1 }] }) } });
  const strip = (v: ReturnType<typeof view>) => ({ ...v, outputs: v.outputs.map((g) => ({ ...g, kind: undefined, latest: { ...g.latest, kind: undefined, title: undefined }, older: [] })) });
  assert.deepEqual(strip(view(reloaded)), strip(view(live)));
  assert.deepEqual(src.order, ["history", "subscribe"]); // history first, then live
});

test("an older step row never overwrites a newer one", () => {
  let s = reduceTracker(fromHistory({ steps: {} }), delta(step("x", 5, "done")));
  s = reduceTracker(s, delta(step("x", 2, "running")));
  assert.equal(s.steps.x.status, "done");
});

test("stale and blocked marks appear within a second of the event", () => {
  let s = fromHistory({ steps: { a: step("a", 1, "done", { outputs: [{ id: "m", version: 2 }] }), b: step("b", 2, "done", { outputs: [{ id: "f", version: 1 }] }) } });
  assert.deepEqual(outputs(s).map((g) => g.latest.mark), ["fresh", "fresh"]);
  const t0 = Date.now();
  s = reduceTracker(s, { type: "CUSTOM", name: "artifact.stale", value: { artifact_id: "m", version: 2, reason: "fixtures changed" } });
  s = reduceTracker(s, delta(step("b", 3, "blocked", { blocker: "stale input", outputs: [{ id: "f", version: 1 }] })));
  assert.ok(Date.now() - t0 < 1000);
  const marks = Object.fromEntries(outputs(s).map((g) => [g.id, [g.latest.mark, g.latest.reason]]));
  assert.deepEqual(marks, { m: ["stale", "fixtures changed"], f: ["blocked", "stale input"] });
});

test("a stale step marks its outputs stale after reload too", () => {
  const s = fromHistory({ steps: { a: step("a", 3, "stale", { blocker: "input changed", outputs: [{ id: "m", version: 1 }] }) } });
  assert.equal(outputs(s)[0].latest.mark, "stale");
});

test("v1 against v2 lists changed fields; missing content is Unknown, not guessed", () => {
  let s = fromHistory({ steps: {} });
  const saved = (version: number, content: Record<string, string>): TrackerEvent => ({ type: "CUSTOM", name: "artifact.saved", value: { artifact_id: "m", version, kind: "matrix", content } });
  s = reduceTracker(s, saved(1, { price: "10", sku: "A" }));
  s = reduceTracker(s, saved(2, { price: "12", region: "UK", sku: "A" }));
  assert.deepEqual(compareVersions(s, "m", 1, 2), [{ field: "price", before: "10", after: "12" }, { field: "region", before: null, after: "UK" }]);
  assert.equal(compareVersions(s, "m", 1, 3), null);
});

test("activity shows running skill and code, SDK calls, sub-agent lanes and the model mode", () => {
  let s = fromHistory({ steps: { a: step("a", 1, "running", { skill: "check-pages@1", code_hash: "h1" }) } });
  s = reduceTracker(s, { type: "CUSTOM", name: "code.started", value: { code_hash: "h1", mode: "fake" } });
  s = reduceTracker(s, { type: "TOOL_CALL_START", toolCallId: "c1", toolCallName: "pages.fetch" });
  s = reduceTracker(s, { type: "TOOL_CALL_END", toolCallId: "c1" });
  s = reduceTracker(s, { type: "CUSTOM", name: "subagent.started", value: { subtask_id: "t1", label: "check acme" } });
  const a = activity(s);
  assert.deepEqual([a.currentSkill, a.currentCodeHash, a.mode], ["check-pages@1", "h1", "fake"]);
  assert.deepEqual(a.calls, [{ callId: "c1", tool: "pages.fetch", done: true }]);
  assert.deepEqual(a.lanes, [{ subtaskId: "t1", label: "check acme", status: "running" }]);
});

test("Why? opens the excerpt; a claim with none is Unverified", () => {
  const s = reduceTracker(fromHistory({ steps: {} }), { type: "CUSTOM", name: "artifact.saved", value: {
    artifact_id: "m", version: 1, kind: "matrix",
    claims: [{ id: "c1", text: "Acme has radar", excerpt: { source_id: "src9", text: "uses 60 GHz radar" } }, { id: "c2", text: "Acme is cheap" }] } });
  assert.deepEqual(whyFor(s, "c1")?.claim.excerpt, { sourceId: "src9", text: "uses 60 GHz radar" });
  assert.equal(whyFor(s, "c2")?.claim.excerpt, null);
  assert.equal(whyFor(s, "nope"), null);
});

test("after a restart the tracker shows what resumed and settled", () => {
  let s = reduceTracker(fromHistory({ steps: {} }), { type: "CUSTOM", name: "recovery.started", value: {} });
  assert.equal(s.recovery?.running, true);
  s = reduceTracker(s, { type: "CUSTOM", name: "recovery.finished", value: { resumed: ["run-1"], settled: ["send-9"] } });
  assert.deepEqual(s.recovery, { running: false, resumed: ["run-1"], settled: ["send-9"] });
});

test("a failed history load is reported and live events still arrive", async () => {
  const src = new FakeSource();
  src.history = async () => { throw new Error("history failed (500)"); };
  const c = new TrackerController(src);
  await c.start("r1");
  src.listener?.(delta(step("x", 1, "running")));
  assert.equal(c.error, "history failed (500)");
  assert.equal(c.snapshot.steps.x.status, "running");
});

test("malformed events are ignored, not guessed", () => {
  const s = reduceTracker(fromHistory({ steps: {} }), { type: "CUSTOM", name: "artifact.stale", value: { version: "x" } });
  assert.deepEqual(s.staleRefs, {});
  assert.deepEqual(stepList(reduceTracker(s, delta({ step_id: 1 }))), []);
});
