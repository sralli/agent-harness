import assert from "node:assert/strict";
import { test } from "node:test";
import { emptyTracker, kindName, nameOfRef, outputs, reduceTracker, type TrackerEvent, type TrackerState } from "../model";
import { compactionLine, formatWorked, needsRecheck, phases, STOPPED, stepRows, summaryLine, turnSummary } from "../views";
import { call, custom, delta, saved, step } from "./fixtures";

const run = (events: TrackerEvent[]): TrackerState => events.reduce(reduceTracker, emptyTracker);

const research = (): TrackerState => run([
  delta(step("s0", 2, "done", { outputs: [{ id: "a1", version: 1 }] })),
  delta(step("s1", 4, "done", { skill: null, label: null, next_action: "check", started_at: "2026-12-04T05:00:01.2Z", finished_at: "2026-12-04T05:00:01.3Z" })),
  delta(step("s2", 6, "done", { phase: "check", skill: "check-pages@1", label: "Checked product pages", started_at: "2026-12-04T05:00:02Z", finished_at: "2026-12-04T05:00:04.4Z" })),
  saved("a1", 1, "company-list", "Companies", { detail: "5 companies" }),
  call("k1", "s0", "products.search"), call("k2", "s0", "products.search"),
  call("k3", "s2", "pages.fetch"), call("k4", "s2", "pages.fetch", "failed", "url=https://q.example"), call("k5", "s2", "pages.fetch", "denied", "url=https://x.example"),
  custom("route.decided", { agent: "research", reason: "The request asks about competitors." }),
]);

test("a skill step and its glue row become one row, with duration and grouped calls", () => {
  const rows = stepRows(research());
  assert.deepEqual(rows.map((r) => r.label), ["Found competitors", "Checked product pages"]);
  assert.equal(rows[0].durationMs, 1100);
  assert.deepEqual(rows[0].groups, [{ tool: "products.search", count: 2 }]);
  assert.deepEqual(rows[1].groups, [{ tool: "pages.fetch", count: 3 }]);
  assert.deepEqual(rows[1].problems.map((c) => c.outcome), ["failed", "denied"]); // bad calls are listed on their own
});

test("a call made by a glue row counts for the step before it", () => {
  const s = reduceTracker(research(), call("k9", "s1", "docs.read"));
  assert.equal(stepRows(s)[0].callCount, 3);
});

test("the run line counts steps, calls and outputs", () => {
  const t = turnSummary(research());
  assert.deepEqual(t, { ms: 4400, steps: 2, calls: 5, distinct: 5, outputs: 1 });
  assert.equal(summaryLine(t), "Worked for 4 s · 2 steps · 5 tool calls · 1 output");
});

test("worked time reads under 1 s, whole seconds, then minutes", () => {
  assert.equal(formatWorked(0), "under 1 s");
  assert.equal(formatWorked(999), "under 1 s");
  assert.equal(formatWorked(7400), "7 s");
  assert.equal(formatWorked(59_400), "59 s");
  assert.equal(formatWorked(65_000), "1 min 5 s");
  assert.equal(summaryLine({ ms: 300, steps: 1, calls: 0, distinct: 0, outputs: 0 }), "Worked for under 1 s · 1 step · 0 tool calls · 0 outputs");
  assert.equal(summaryLine({ ms: null, steps: 4, calls: 151, distinct: 52, outputs: 3 }), "Working · 4 steps · 151 tool calls, 52 distinct · 3 outputs");
});

test("a replayed tool call shows once and an unknown outcome is dropped", () => {
  const s = run([call("k1", "s0", "pages.fetch"), call("k1", "s0", "pages.fetch"), call("k2", "s0", "pages.fetch", "weird")]);
  assert.equal(s.calls.length, 1);
});

test("phases show step counts and the reason a phase cannot go on", () => {
  const s = reduceTracker(research(), delta(step("s9", 8, "blocked", { phase: "select", skill: null, label: null, blocker: "missing: selection" })));
  const list = phases(s);
  assert.deepEqual(list.map((p) => [p.phase, p.steps, p.status]), [["discover", 1, "done"], ["check", 1, "done"], ["select", 0, "waiting"]]);
  assert.equal(list[2].reason, "Waiting for selection");
});

test("phases follow the manifest order even when a change re-runs an earlier phase later", () => {
  const s0 = run([
    delta(step("s1", 1, "done", { phase: "select", skill: null, label: null })),
    delta(step("s2", 2, "done", { phase: "prepare" })),
    delta(step("s3", 3, "done", { phase: "compare" })),
    delta(step("s4", 4, "done", { phase: "recommend" })),
    delta(step("s5", 5, "done", { phase: "packet" })),
  ]);
  assert.deepEqual(phases(s0).map((p) => p.phase), ["select", "prepare", "compare", "recommend", "packet"]); // no manifest yet: first seen
  const s = { ...s0, phaseOrder: ["intake", "prior_art", "compare", "recommend", "select", "prepare", "packet", "handoff"] };
  assert.deepEqual(phases(s).map((p) => p.phase), ["compare", "recommend", "select", "prepare", "packet"]);
});

test("outputs carry names and say what they were made from", () => {
  const s = run([
    delta(step("s0", 1, "done", { outputs: [{ id: "a1", version: 1 }] })),
    delta(step("s1", 2, "done", { skill: "build@1", outputs: [{ id: "a2", version: 1 }], input_versions: [{ id: "a1", version: 1 }] })),
    saved("a1", 1, "company-list", "Companies"), saved("a2", 1, "competitor-matrix", "Competitor matrix", { detail: "5 companies by 5 features" }),
  ]);
  const matrix = outputs(s).find((g) => g.id === "a2")?.latest;
  assert.deepEqual([matrix?.name, matrix?.detail, matrix?.madeFrom.map((m) => m.name)], ["Competitor matrix", "5 companies by 5 features", ["Companies"]]);
});

test("a later artifact event adds to the earlier one and never blanks it", () => {
  const s = run([custom("artifact.saved", { artifact_id: "a1", version: 1 }), saved("a1", 1, "form", "Disclosure form · INV-1"), custom("artifact.saved", { artifact_id: "a1", version: 1 })]);
  assert.equal(s.saved["a1@1"].name, "Disclosure form · INV-1");
});

// The inspector's recheck button.
const withOutput = (extra: Record<string, unknown>, more: TrackerEvent[] = []) =>
  run([delta(step("s0", 1, "done", { outputs: [{ id: "a1", version: 1 }], ...extra })), saved("a1", 1, "feature-matrix", "Claim chart · INV-1"), ...more]);

test("the recheck button shows when an output is stale", () => {
  assert.equal(needsRecheck(withOutput({}, [custom("artifact.stale", { artifact_id: "a1", version: 1, reason: "new prior art" })])), true);
});

test("the recheck button shows when a change blocked a step, and still shows after a reload", () => {
  assert.equal(needsRecheck(withOutput({ status: "blocked", blocker: "contributor P-5 is outside the company" })), true);
});

test("the recheck button stays hidden for a plain run, a wait for a selection, or a run that ended blocked", () => {
  assert.equal(needsRecheck(withOutput({})), false);
  assert.equal(needsRecheck(withOutput({ status: "blocked", skill: null, blocker: "missing: selection" })), false);
  assert.equal(needsRecheck(withOutput({ status: "blocked", skill: null, blocker: "evidence is thin" })), false);
});

test("the recheck button goes away once a newer version replaces the stale one", () => {
  const stale = withOutput({}, [custom("artifact.stale", { artifact_id: "a1", version: 1, reason: "new prior art" })]);
  const after = run([
    delta(step("s0", 1, "done", { outputs: [{ id: "a1", version: 1 }] })),
    custom("artifact.stale", { artifact_id: "a1", version: 1, reason: "new prior art" }),
    delta(step("s5", 5, "done", { outputs: [{ id: "a1", version: 2 }] })), saved("a1", 2, "feature-matrix", "Claim chart · INV-1"),
  ]);
  assert.equal(needsRecheck(stale), true);
  assert.equal(needsRecheck(after), false);
});

test("a stale kind the app does not recheck does not keep the button alive", () => {
  const other = run([
    delta(step("s0", 1, "done", { outputs: [{ id: "c1", version: 1 }] })), saved("c1", 1, "competitor-matrix", "Competitor matrix"),
    custom("artifact.stale", { artifact_id: "c1", version: 1, reason: "new fact" }),
  ]);
  assert.equal(needsRecheck(other), false);
});

test("waiting for a person is shown as waiting, not as blocked", () => {
  const wait = delta(step("s9", 8, "blocked", { phase: "select", skill: null, label: null, blocker: "missing: selection" }));
  const s = reduceTracker(research(), wait);
  assert.equal(phases(s).find((p) => p.phase === "select")?.status, "waiting");
  assert.equal(stepRows(s).find((r) => r.id === "s9")?.status, "waiting");
  const answered = reduceTracker(s, delta(step("s10", 9, "done", { phase: "prepare" })));
  assert.equal(phases(answered).find((p) => p.phase === "select")?.status, "done"); // the person chose and later steps ran
  assert.equal(phases(answered).find((p) => p.phase === "select")?.reason, null);
  const changed = reduceTracker(research(), delta(step("s9", 8, "blocked", { phase: "select", skill: null, label: null, blocker: "contributor P-5 is outside the company" })));
  assert.equal(phases(changed).find((p) => p.phase === "select")?.status, "blocked"); // red is for blocked work
});

test("names for kinds follow the backend label map when no name came", () => {
  assert.equal(kindName("invention-record-inv-1"), "Invention record \u00b7 INV-1");
  assert.deepEqual(["experiment", "selection", "counsel_packet", "form"].map(kindName), ["Proposed customer test", "Your selection", "Counsel packet", "Form"]);
  const s = emptyTracker;
  assert.equal(nameOfRef(s, { id: "x", version: 1, kind: "form", name: "Disclosure form \u00b7 INV-1" }), "Disclosure form \u00b7 INV-1");
  assert.equal(nameOfRef(s, { id: "x", version: 1, kind: "experiment" }), "Proposed customer test");
});

test("a context.compacted event is one line in the Activity tab", () => {
  const s = [custom("context.compacted", { step_id: "s1", kind: "trim", before_tokens: 52_300, after_tokens: 18_000 }),
    custom("context.compacted", { step_id: "s1", kind: "summary_skipped", before_tokens: 80_000, after_tokens: 80_000 }),
    custom("context.compacted", { step_id: "s1", kind: "trim" })].reduce(reduceTracker, emptyTracker); // the last one is incomplete: ignored
  assert.equal(s.compactions.length, 2);
  assert.equal(compactionLine(s.compactions[0]), "Trimmed old tool results: 52k to 18k tokens");
  assert.match(compactionLine(s.compactions[1]), /^Could not summarise earlier tool calls/);
});

test("a step that Stop ended shows as stopped", () => {
  const step = { step_id: "s1", seq: 1, phase: "work", status: "failed", blocker: STOPPED, agent: "research", skill: "check-pages@1" };
  const s = run([{ type: "STATE_SNAPSHOT", snapshot: { steps: { s1: step } } }]);
  assert.equal(phases(s)[0].status, "stopped");
  assert.equal(stepRows(s)[0].status, "stopped");
});

test("each step row says how its code was written", () => {
  const rows = stepRows(run([
    delta(step("m", 1, "done", { code_source: "model" })),
    delta(step("s", 2, "done", { code_source: "script" })),
    delta(step("f", 3, "done", { code_source: "fallback", fallback_reason: "model code failed the contract 3 times; ran the tested script" })),
    delta(step("n", 4, "done", { skill: "x@1", label: "No code" })),
  ]));
  assert.deepEqual(rows.map((r) => r.codeLabel), ["model code", "script", "fallback (model code failed the contract 3 times; ran the tested script)", null]);
});
