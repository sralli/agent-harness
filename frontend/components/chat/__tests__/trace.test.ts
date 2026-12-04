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
  assert.equal(problemText({ callId: "f", tool: "pages.fetch", stepId: null, argsSummary: "", argsHash: "", outcome: "failed", reason: null }), "A page could not be fetched");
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

test("only failed calls count as failed; a denied call says why and an approval is no failure", () => {
  const raw = (key: string, outcome: string, extra: Record<string, unknown> = {}) => ({ type: "CUSTOM", name: "tool.call", value: { call_key: key, tool: "pages.fetch", outcome, step_id: "s1", args_summary: "", args_hash: key, ...extra } }) as TrackerEvent;
  let t = reduceTracker(emptyTracker, snapshot(step("s1", 1, "done")));
  t = reduceTracker(t, raw("a", "ok"));
  t = reduceTracker(t, raw("b", "denied", { tool: "packets.request_send", reason: "permission denied: agent research may not use packets.request_send" }));
  t = reduceTracker(t, raw("c", "limit"));
  assert.equal(pastSummary(t), "Fetched 2 pages, requested 1 send · 1 denied: research cannot call packets.request_send · 1 stopped at the call limit");
  const failed = reduceTracker(t, raw("d", "failed"));
  assert.match(pastSummary(failed), /· 1 failed · 1 denied/);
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
  const c = (id: string, hash: string, summary = "") => ({ callId: id, tool: "products.search", stepId: "s", argsSummary: summary, argsHash: hash, outcome: "ok" as const, reason: null });
  assert.equal(newCalls([c("a", "h1"), c("b", "h1"), c("c", "h2")]).length, 2);
  // the shortened summary alone does not make two asks the same: the whole arguments differ
  assert.equal(newCalls([c("a", "h1", "q=radar..."), c("b", "h2", "q=radar...")]).length, 2);
  assert.equal(friendlyRef("notes/INV-1-self-calibration v2"), "INV-1 notes v2");
  assert.equal(friendlyRef("SYN-US-4100001@34e0dd62"), "Publication SYN-US-4100001");
  assert.equal(friendlyRef("Competitor matrix v1"), "Competitor matrix v1");
});

test("a conflict citation carries both sides, each with its excerpt", () => {
  const src = (id: string, label: string, excerpt: string) => ({ id, label, excerpt, url: null, date: null, artifact: null });
  const report = parseReport({
    title: "r", agent: "research", overview: "Prices differ [1].", stats: { steps: 1, tool_calls: 1, outputs: 1, unverified: 0 }, follow_ups: [], caveats: [],
    findings: [{ id: "F1", text: "NimbleRoom shows two prices", kind: "conflict", sources: [src("src_a", "NimbleRoom page, $4", "Price: $4 per sensor per month"), src("src_b", "NimbleRoom page, $6", "Count plan: $6 per sensor per month, minimum 20 sensors.")] }],
    citations: [{ n: 1, finding_id: "F1" }],
  });
  assert.ok(report);
  const cited = citedFindings(report).get(1);
  assert.deepEqual(cited?.shown.map((s) => s.excerpt), ["Price: $4 per sensor per month", "Count plan: $6 per sensor per month, minimum 20 sensors."]);
});

test("the company merge is worded from the saved results, not the number of calls", () => {
  let t = reduceTracker(emptyTracker, snapshot(step("s1", 1, "done")));
  for (let i = 0; i < 10; i++) t = reduceTracker(t, call(`c${i}`, "companies.resolve"));
  t = reduceTracker(t, { type: "CUSTOM", name: "artifact.saved", value: { artifact_id: "a1", version: 1, kind: "competitor-leads", name: "Leads", detail: "10 leads", status: "current", made_from: [] } } as TrackerEvent);
  t = reduceTracker(t, { type: "CUSTOM", name: "artifact.saved", value: { artifact_id: "a2", version: 1, kind: "company-list", name: "Companies", detail: "5 companies", status: "current", made_from: [] } } as TrackerEvent);
  assert.equal(pastSummary(t), "Merged 10 leads into 5 companies");
  assert.equal(pastSummary(reduceTracker(emptyTracker, call("x", "companies.resolve"))), "Merged leads into companies");
});
