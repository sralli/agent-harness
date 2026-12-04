import assert from "node:assert/strict";
import { test } from "node:test";
import type { ApprovalInterrupt } from "../../../app/(chat)/lib/contract";
import { emptyTracker, reduceTracker, type TrackerEvent } from "../../tracker/model";
import { call, custom, delta, saved, step } from "../../tracker/__tests__/fixtures";
import { approvalFacts, CHIPS_SHOWN, replacesReply, splitChips, turnCards } from "../scenarios";

const run = (events: TrackerEvent[]) => events.reduce(reduceTracker, emptyTracker);

const change = custom("change.summary", {
  changes: [{ id: "CH-1", title: "closer prior art" }, { id: "CH-2", title: "outside contributor" }],
  rerun: [{ id: "a1", version: 1, kind: "feature-matrix" }, { id: "a9", version: 2, kind: "recommendations" }, { id: "a2", version: 1, kind: "form" }],
  blocked: [{ id: "a2", version: 1, kind: "form" }],
  kept: [{ id: "a3", version: 1, kind: "competitor-matrix" }],
  approvals_cancelled: [{ id: "apr_1", version: 3, kind: "approval" }],
  counsel_questions: ["Who owns the calibration mechanism?"],
  recheck_available: true,
});
const named = [saved("a1", 1, "feature-matrix", "Claim chart · INV-1"), saved("a4", 3, "counsel_packet", "Counsel packet · INV-1")];

test("the change card has four groups of named chips, the counsel questions and a recheck button", () => {
  const cards = turnCards(run([...named, change]));
  assert.equal(cards.length, 1);
  const card = cards[0];
  assert.equal(card.type, "change");
  if (card.type !== "change") return;
  assert.deepEqual(card.changes.map((c) => c.id), ["CH-1", "CH-2"]);
  assert.deepEqual(card.groups.map((g) => g.title), ["To run again", "Blocked for counsel", "Kept as is", "Approvals cancelled"]);
  assert.deepEqual(card.groups[0].chips.map((c) => c.name), ["Claim chart · INV-1", "Recommendations"]); // the second falls back to its kind
  assert.deepEqual(card.groups[1].chips.map((c) => c.name), ["Form"]);
  assert.deepEqual(card.groups[3].chips.map((c) => [c.name, c.version]), [["Approval to send packet", 3]]); // an approval id is not looked up as an artifact
  assert.deepEqual(card.questions, ["Who owns the calibration mechanism?"]);
  assert.equal(card.recheck, true);
  assert.equal(replacesReply(cards), true);
});

test("empty groups are left out, and nothing at all gives no button", () => {
  const empty = custom("change.summary", { changes: [], rerun: [], blocked: [], kept: [], approvals_cancelled: [], counsel_questions: [], recheck_available: false });
  const card = turnCards(run([empty]))[0];
  assert.deepEqual(card.type === "change" ? [card.groups, card.recheck] : null, [[], false]);
});

test("without recheck_available the card has no recheck button", () => {
  const off = custom("change.summary", { ...(change as { value: object }).value, recheck_available: false });
  const card = turnCards(run([off]))[0];
  assert.equal(card.type === "change" && card.recheck, false);
});

test("an older backend sends no change.summary: no change card, the reply text stays", () => {
  const cards = turnCards(run([...named]));
  assert.deepEqual(cards.filter((c) => c.type === "change"), []);
  assert.equal(replacesReply(cards), false);
});

test("a malformed change.summary is ignored", () => {
  assert.deepEqual(turnCards(run([custom("change.summary", { changes: "no" })])), []);
});

test("the recheck result card gives the summary, the shortlist outcome and what is still blocked", () => {
  const result = custom("change.result", { summary: "INV-1 now overlaps a closer family; INV-4 moves up.", shortlist_changed: true, still_blocked: [{ id: "a2", version: 2, kind: "form" }] });
  const card = turnCards(run([result]))[0];
  assert.equal(card.type, "changeResult");
  if (card.type !== "changeResult") return;
  assert.deepEqual([card.summary, card.shortlistChanged, card.stillBlocked.map((c) => c.name)], ["INV-1 now overlaps a closer family; INV-4 moves up.", true, ["Form"]]);
});

test("a denied call earns a blocked card naming the tool and the agent", () => {
  const cards = turnCards(run([delta(step("s0", 1, "done")), call("k1", "s0", "packets.request_send", "denied")]));
  assert.deepEqual(cards, [{ type: "blocked", key: "k1", tool: "packets.request_send", agent: "research" }]);
});

test("a partial run lists what was saved and what stays open; a limit counts too", () => {
  const cards = turnCards(run([
    delta(step("s0", 1, "done", { outputs: [{ id: "a1", version: 1 }] })), saved("a1", 1, "page-check", "Page checks"),
    delta(step("s1", 2, "partial", { skill: null, blocker: "2 pages were not fetched", outputs: [{ id: "a1", version: 1 }] })), call("k1", "s0", "pages.fetch", "limit"),
  ]));
  const card = cards.find((c) => c.type === "partial");
  assert.deepEqual(card, { type: "partial", limit: true, saved: ["Page checks"], unverified: ["2 pages were not fetched"] });
});

test("a resumed run shows how many runs and sends were picked up", () => {
  const cards = turnCards(run([custom("recovery.finished", { resumed: ["run-1"], settled: ["send-9", "send-10"] })]));
  assert.deepEqual(cards, [{ type: "resumed", resumed: 1, settled: 2 }]);
});

test("a packet with field counts earns a form status card", () => {
  const cards = turnCards(run([
    delta(step("s0", 1, "done", { outputs: [{ id: "p1", version: 1 }] })),
    saved("p1", 1, "counsel_packet", "Counsel packet · INV-4", { field_counts: { complete: 8, missing: 2, needs_counsel: 2 } }),
  ]));
  assert.deepEqual(cards, [{ type: "form", key: "p1", name: "Counsel packet · INV-4", counts: { complete: 8, missing: 2, needs_counsel: 2 } }]);
});

test("the approval card names the document and what it was built from", () => {
  const a = { id: "i", type: "approval", approvalId: "x", fingerprint: "f", tool: "packets.request_send", recipient: "counsel", packetId: "p1", packetVersion: 1, args: {} } as ApprovalInterrupt;
  const s = run([
    delta(step("s0", 1, "done", { outputs: [{ id: "p1", version: 1 }] })),
    saved("p1", 1, "counsel_packet", "Counsel packet · INV-1", { made_from: [{ id: "f1", version: 1, name: "Disclosure form · INV-1" }] }),
  ]);
  assert.deepEqual(approvalFacts(s, a), { document: "Counsel packet · INV-1", builtFrom: ["Disclosure form · INV-1"] });
  assert.deepEqual(approvalFacts(emptyTracker, a), { document: "p1", builtFrom: [] });
});

test("a long group shows the first six chips and a +N more", () => {
  const kept = Array.from({ length: 20 }, (_, i) => ({ id: `k${i}`, version: 1, kind: "form", name: `Form ${i}` }));
  const card = turnCards(run([custom("change.summary", { changes: [], rerun: [], blocked: [], kept, approvals_cancelled: [], counsel_questions: [], recheck_available: true })]))[0];
  assert.equal(card.type, "change");
  if (card.type !== "change") return;
  const chips = card.groups[0].chips;
  assert.deepEqual([CHIPS_SHOWN, splitChips(chips, false).shown.length, splitChips(chips, false).extra], [6, 6, 14]);
  assert.deepEqual([splitChips(chips, true).shown.length, splitChips(chips, true).extra], [20, 0]);
});

test("a ref the backend named keeps its name on the chip", () => {
  const result = custom("change.result", { summary: "s", shortlist_changed: false, still_blocked: [{ id: "p1", version: 2, kind: "counsel_packet", name: "Counsel packet \u00b7 INV-1" }] });
  const card = turnCards(run([result]))[0];
  assert.deepEqual(card.type === "changeResult" ? card.stillBlocked.map((c) => c.name) : null, ["Counsel packet \u00b7 INV-1"]);
});

test("a recheck result card replaces the reply that says the same", () => {
  const cards = turnCards(run([custom("change.result", { summary: "s", shortlist_changed: false, still_blocked: [] })]));
  assert.equal(replacesReply(cards), true);
});
