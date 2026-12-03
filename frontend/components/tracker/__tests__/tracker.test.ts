import assert from "node:assert/strict";
import { test } from "node:test";
import { TrackerController, type TrackerSource } from "../controller";
import { emptyTracker, nextLabel, activity, allClaims, compareVersions, fromHistory, outputs, reduceTracker, stepList, whyFor, type RunHistoryView, type TrackerEvent, type TrackerState } from "../model";

const step = (id: string, seq: number, status: string, extra: Record<string, unknown> = {}) => ({
  step_id: id, seq, status, phase: "synthesize", agent: "research", skill: "build-matrix@1", blocker: null,
  input_versions: [], outputs: [], next_action: null, code_hash: null, parent_step_id: null, subtask_id: null, ...extra,
});
const delta = (s: unknown): TrackerEvent => ({ type: "STATE_DELTA", delta: [{ op: "replace", path: `/steps/x`, value: s }] });

class FakeSource implements TrackerSource {
  listener: ((e: TrackerEvent) => void) | null = null;
  order: string[] = [];
  persisted: RunHistoryView = { steps: {} };
  async history() { this.order.push("history"); return this.persisted; }
  subscribe(_run: string, on: (e: TrackerEvent) => void) { this.order.push("subscribe"); this.listener = on; return () => { this.listener = null; }; }
}

// The whole tracker as a person sees it: every panel, compared whole.
const view = (s: TrackerState) => ({
  steps: stepList(s), outputs: outputs(s), activity: activity(s), claims: allClaims(s), recovery: s.recovery,
  diff: compareVersions(s, "matrix", 1, 2),
});

const saved = (version: number, extra: Record<string, unknown>): TrackerEvent => ({
  type: "CUSTOM", name: "artifact.saved", value: { artifact_id: "matrix", version, kind: "matrix", title: "Competitor matrix", ...extra },
});
const claim = { id: "c1", text: "Acme has radar", excerpt: { source_id: "src9", text: "uses 60 GHz radar" } };

test("a run's tracker after reload matches the one seen live", async () => {
  const src = new FakeSource();
  const c = new TrackerController(src);
  await c.start("r1");
  const s1 = step("s1", 2, "stale", { skill: "find-competitors@1", blocker: "fixtures changed", outputs: [{ id: "matrix", version: 2 }, { id: "matrix", version: 1 }] });
  const sub = step("sub1", 3, "done", { subtask_id: "t1", parent_step_id: "s1", skill: "check-pages@1" });
  const s2 = step("s2", 4, "blocked", { blocker: "needs geography", outputs: [{ id: "form", version: 1 }] });
  const events: TrackerEvent[] = [
    delta(step("s1", 1, "running", { skill: "find-competitors@1" })), delta(s1), delta(sub), delta(s2),
    saved(1, { content: { price: "10" } }), saved(2, { content: { price: "12" }, claims: [claim] }),
    { type: "CUSTOM", name: "artifact.saved", value: { artifact_id: "form", version: 1, kind: "form", title: "Disclosure" } },
    { type: "CUSTOM", name: "artifact.stale", value: { artifact_id: "matrix", version: 2, reason: "fixtures changed" } },
    { type: "CUSTOM", name: "code.started", value: { code_hash: "h1", mode: "fake" } },
    { type: "TOOL_CALL_START", toolCallId: "k1", toolCallName: "pages.fetch" }, { type: "TOOL_CALL_END", toolCallId: "k1" },
    { type: "CUSTOM", name: "recovery.finished", value: { resumed: ["run-1"], settled: ["send-9"] } },
  ];
  events.forEach((e) => src.listener?.(e));
  // What the server persists for the same run (tool-call log, artifacts, model mode, recovery).
  src.persisted = {
    steps: { s1, sub1: sub, s2 },
    tool_calls: [{ call_key: "k1", tool: "pages.fetch" }],
    artifacts: [
      { artifact_id: "matrix", version: 1, kind: "matrix", title: "Competitor matrix", content: { price: "10" } },
      { artifact_id: "matrix", version: 2, kind: "matrix", title: "Competitor matrix", content: { price: "12" }, claims: [claim], status: "stale", stale_reason: "fixtures changed" },
      { artifact_id: "form", version: 1, kind: "form", title: "Disclosure" },
    ],
    mode: "fake", recovery: { resumed: ["run-1"], settled: ["send-9"] },
  };
  const reloaded = new TrackerController(src);
  src.order = [];
  await reloaded.start("r1");
  assert.deepEqual(view(reloaded.snapshot), view(c.snapshot)); // nothing stripped
  assert.deepEqual(src.order, ["history", "subscribe"]); // history first, then live
  assert.ok(outputs(reloaded.snapshot).every((g) => g.kind !== "Unknown kind"));
});

test("after a restart the tracker shows what resumed and settled from history", async () => {
  // Boot recovery ran before this browser subscribed, so no recovery.* event ever arrives here.
  const src = new FakeSource();
  src.persisted = { steps: { a: step("a", 2, "running", { attempt: 2 }) }, recovery: { resumed: ["run-1"], settled: ["send-9"] } };
  const c = new TrackerController(src);
  await c.start("run-1");
  assert.deepEqual(c.snapshot.recovery, { running: false, resumed: ["run-1"], settled: ["send-9"] });
});

test("an older step row never overwrites a newer one", () => {
  let s = reduceTracker(fromHistory({ steps: {} }), delta(step("x", 5, "done")));
  s = reduceTracker(s, delta(step("x", 2, "running")));
  assert.equal(s.steps.x.status, "done");
});

test("stale and blocked marks appear within a second of the event", async () => {
  const src = new FakeSource();
  src.persisted = { steps: { a: step("a", 1, "done", { outputs: [{ id: "m", version: 2 }] }), b: step("b", 2, "done", { outputs: [{ id: "f", version: 1 }] }) } };
  const c = new TrackerController(src);
  const seen: TrackerState[] = [];
  c.subscribe((s) => seen.push(s));
  await c.start("r1");
  assert.deepEqual(outputs(c.snapshot).map((g) => g.latest.mark), ["fresh", "fresh"]);
  const t0 = Date.now();
  src.listener?.({ type: "CUSTOM", name: "artifact.stale", value: { artifact_id: "m", version: 2, reason: "fixtures changed" } });
  src.listener?.(delta(step("b", 3, "blocked", { blocker: "stale input", outputs: [{ id: "f", version: 1 }] })));
  assert.ok(Date.now() - t0 < 1000);
  const marks = Object.fromEntries(outputs(seen.at(-1) as TrackerState).map((g) => [g.id, [g.latest.mark, g.latest.reason]]));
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

test("the tracker shows which execution mode a run used, Unknown when the API does not say", () => {
  assert.equal(activity(fromHistory({ steps: {}, execution_mode: "tools" })).executionMode, "tools");
  assert.equal(activity(fromHistory({ steps: {} })).executionMode, null);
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

test("a failed history load is reported and live events still arrive", async () => {
  const src = new FakeSource();
  src.history = async () => { throw new Error("history failed (500)"); };
  const c = new TrackerController(src);
  const seen: TrackerState[] = [];
  c.subscribe((s) => seen.push(s));
  await c.start("r1");
  src.listener?.(delta(step("x", 1, "running")));
  // The view needs a new state object, or React skips the re-render and the alert never shows.
  assert.equal(seen[0].error, "history failed (500)");
  assert.notEqual(seen[0], emptyTracker);
  assert.equal(c.snapshot.error, "history failed (500)");
  assert.equal(c.snapshot.steps.x.status, "running");
});

test("malformed events are ignored, not guessed", () => {
  const s = reduceTracker(fromHistory({ steps: {} }), { type: "CUSTOM", name: "artifact.stale", value: { version: "x" } });
  assert.deepEqual(s.staleRefs, {});
  assert.deepEqual(stepList(reduceTracker(s, delta({ step_id: 1 }))), []);
});

test("a start superseded or stopped before its history returns never subscribes", async () => {
  const subscribed: string[] = [];
  const open = new Set<string>();
  const pending: Record<string, () => void> = {};
  const src: TrackerSource = {
    history: (run) => new Promise((resolve) => { pending[run] = () => resolve({ steps: {} }); }),
    subscribe: (run) => { subscribed.push(run); open.add(run); return () => open.delete(run); },
  };
  const c = new TrackerController(src);
  const first = c.start("r1");
  c.stop();
  const second = c.start("r2");
  pending.r1(); pending.r2();
  await Promise.all([first, second]);
  assert.deepEqual(subscribed, ["r2"]);
  c.stop();
  assert.equal(open.size, 0);
});

test("missing phase, agent and sub-agent status show as Unknown, not a default", () => {
  let s = reduceTracker(fromHistory({ steps: {} }), delta({ step_id: "z", seq: 1, status: "running" }));
  assert.deepEqual([s.steps.z.phase, s.steps.z.agent], ["Unknown", "Unknown"]);
  s = reduceTracker(s, { type: "CUSTOM", name: "subagent.finished", value: { subtask_id: "t1" } });
  assert.equal(s.lanes.t1.status, "Unknown");
});

test("next label: done, waiting for a person, or the recorded action", () => {
  const v = (status: string, extra: Record<string, unknown> = {}) => step("a", 1, status, extra) as never;
  assert.equal(nextLabel(v("done")), "done");
  assert.equal(nextLabel(v("waiting", { next_action: "ask_user" })), "waiting for selection");
  assert.equal(nextLabel(v("blocked", { blocker: "missing: selection" })), "waiting for selection");
  assert.equal(nextLabel(v("done", { next_action: "decide" })), "decide");
  assert.equal(nextLabel(v("failed")), "Unknown");
});
