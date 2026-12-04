import assert from "node:assert/strict";
import { test } from "node:test";
import { emptyTracker, reduceTracker, type TrackerEvent } from "../../tracker/model";
import { citedFindings, parseReport, splitCitations } from "../../report/model";
import { currentLabel, pastSummary, problemText, toolPhrase } from "../traceWords";

const step = (id: string, seq: number, status: string, over: Record<string, unknown> = {}) => ({
  step_id: id, seq, phase: "work", status, agent: "research", skill: "check-pages@1", label: "Checked product pages", present: "Checking product pages", ...over,
});
const call = (key: string, tool: string, outcome = "ok", stepId = "s1") => ({ type: "CUSTOM", name: "tool.call", value: { call_key: key, tool, outcome, step_id: stepId, args_summary: "" } }) as TrackerEvent;
const snapshot = (...steps: Record<string, unknown>[]): TrackerEvent => ({ type: "STATE_SNAPSHOT", snapshot: { steps: Object.fromEntries(steps.map((s) => [s.step_id as string, s])) } });

test("tool calls read as plain sentences with failures counted", () => {
  let t = reduceTracker(emptyTracker, snapshot(step("s1", 1, "done")));
  for (let i = 0; i < 8; i++) t = reduceTracker(t, call(`p${i}`, "products.search"));
  for (let i = 0; i < 6; i++) t = reduceTracker(t, call(`f${i}`, "pages.fetch", i === 0 ? "failed" : "ok"));
  assert.equal(pastSummary(t), "Searched 8 products, fetched 6 pages · 1 failed");
  assert.equal(toolPhrase("pages.fetch", 1), "fetched 1 page");
  assert.equal(toolPhrase("odd.tool", 2), "used odd tool 2 times");
  assert.equal(problemText({ callId: "f", tool: "pages.fetch", stepId: null, argsSummary: "", argsHash: "", outcome: "failed" }), "A page could not be fetched");
  assert.doesNotMatch(pastSummary(t), /products\.search|×/);
});

test("a failed call that a retry answered is recovered, not failed", () => {
  const withHash = (key: string, outcome: string, hash: string, stepId = "s1") => ({ type: "CUSTOM", name: "tool.call", value: { call_key: key, tool: "pages.fetch", outcome, step_id: stepId, args_summary: "", args_hash: hash } }) as TrackerEvent;
  let t = reduceTracker(emptyTracker, snapshot(step("s1", 1, "done"), step("s2", 2, "done")));
  t = reduceTracker(t, withHash("k1", "failed", "same"));
  t = reduceTracker(t, withHash("k2", "ok", "same", "s2"));
  t = reduceTracker(t, withHash("k3", "failed", "other"));
  assert.equal(pastSummary(t), "Fetched 2 pages · 1 failed"); // only the ask nothing answered
});

test("while a step runs the header names it in the present tense", () => {
  const t = reduceTracker(emptyTracker, snapshot(step("s1", 1, "done", { present: "Setting the scope" }), step("s2", 2, "running")));
  assert.equal(currentLabel(t), "Checking product pages");
  assert.equal(currentLabel(emptyTracker), null);
});

test("citation numbers resolve only to findings the report lists", () => {
  const report = parseReport({
    title: "r", agent: "research", overview: "Prices differ [1]. Another claim [2].", stats: { steps: 1, tool_calls: 1, outputs: 1, unverified: 0 }, follow_ups: [], caveats: [],
    findings: [{ id: "F1", text: "Prices differ", kind: "conflict", sources: [{ id: "src_a", label: "Vendor page", excerpt: "Price: $4", url: null, date: null, artifact: null }] }],
    citations: [{ n: 1, finding_id: "F1" }, { n: 2, finding_id: "F9" }],
  });
  assert.ok(report);
  const cited = citedFindings(report);
  assert.deepEqual([...cited.keys()], [1]);
  assert.equal(cited.get(1)?.source?.excerpt, "Price: $4");
  assert.deepEqual(splitCitations("Prices differ [1]. Other [2].", new Set(cited.keys())), [{ text: "Prices differ " }, { cite: 1 }, { text: ". Other [2]." }]);
});

test("a repeated ask for the same thing is counted once, and refs read in words", async () => {
  const { newCalls } = await import("../traceWords");
  const { friendlyRef } = await import("../../cards/tables");
  const c = (id: string, hash: string, summary = "") => ({ callId: id, tool: "products.search", stepId: "s", argsSummary: summary, argsHash: hash, outcome: "ok" as const });
  assert.equal(newCalls([c("a", "h1"), c("b", "h1"), c("c", "h2")]).length, 2);
  // the shortened summary alone does not make two asks the same: the whole arguments differ
  assert.equal(newCalls([c("a", "h1", "q=radar..."), c("b", "h2", "q=radar...")]).length, 2);
  assert.equal(friendlyRef("notes/INV-1-self-calibration v2"), "INV-1 notes v2");
  assert.equal(friendlyRef("SYN-US-4100001@34e0dd62"), "Publication SYN-US-4100001");
  assert.equal(friendlyRef("Competitor matrix v1"), "Competitor matrix v1");
});
