import assert from "node:assert/strict";
import { test } from "node:test";
import { reduce, initialState } from "../../../app/(chat)/lib/chatState";
import { toInterrupt, type AgUiEvent, type ApprovalInterrupt, type RawInterrupt } from "../../../app/(chat)/lib/contract";
import { emptyTracker, reduceTracker, type TrackerEvent } from "../../tracker/model";
import { delta, saved, step } from "../../tracker/__tests__/fixtures";
import { stepRows } from "../../tracker/views";
import { whyView, WHY_HINT } from "../../tracker/why";
import { beginEdit, EDITED_NOTE, editedNote, endEdit, fieldLabel, idleFlow } from "../approvalEdit";
import { recheckShown } from "../scenarios";
import { chipView, parseTable, rowChips, type SourceChip } from "../tables";

const run = (events: TrackerEvent[]) => events.reduce(reduceTracker, emptyTracker);
const raw = (approvalId: string): RawInterrupt => ({
  id: `i-${approvalId}`, reason: "approval", message: "Approve send?",
  metadata: { run_id: "r1", approval_id: approvalId, fingerprint: `fp-${approvalId}`, tool: "packets.request_send", recipient: "counsel@firm.example", packet_id: "pk1", packet_version: 1, args: { packet: "pk1" } },
});
const finish = (approvalId: string): AgUiEvent => ({ type: "RUN_FINISHED", threadId: "t", runId: "r1", outcome: { type: "interrupt", interrupts: [raw(approvalId)] } });

test("a second submit while the first is on its way is refused", () => {
  const first = beginEdit(idleFlow, "a1");
  assert.deepEqual(first, { sending: true, editedFrom: "a1" });
  assert.equal(beginEdit(first!, "a1"), null);
  assert.equal(beginEdit(endEdit(first!), "a1")?.sending, true); // allowed again after it settles
});

test("the fresh approval (a new approval id) gets the note; the edited one and a plain approval do not", () => {
  let s = reduce(initialState, finish("a1"));
  const old = s.pending as ApprovalInterrupt;
  const flow = beginEdit(idleFlow, old.approvalId)!;
  assert.equal(editedNote(flow, old.approvalId), null); // still the old request
  s = reduce(s, { type: "RUN_STARTED", threadId: "t", runId: "r1" });
  s = reduce(s, finish("a2"));
  const fresh = s.pending as ApprovalInterrupt;
  assert.notEqual(fresh.approvalId, old.approvalId);
  assert.equal(editedNote(endEdit(flow), fresh.approvalId), EDITED_NOTE);
  assert.equal(editedNote(idleFlow, fresh.approvalId), null);
  assert.ok(toInterrupt(raw("a3")));
});

test("edit fields are labelled Recipient and Packet", () => {
  assert.equal(fieldLabel("packet"), "Packet");
  assert.equal(fieldLabel("cover_note"), "Cover note");
});

test("the change card shows the button while work is stale, Rechecked after a recheck, nothing otherwise", () => {
  assert.equal(recheckShown(true, true, false), "button");
  assert.equal(recheckShown(true, true, true), "button"); // a second change made work stale again
  assert.equal(recheckShown(true, false, true), "rechecked");
  assert.equal(recheckShown(true, false, false), "none");
  assert.equal(recheckShown(false, true, true), "none");
});

test("a Select step that has been answered shows no 'missing: selection'", () => {
  const waiting = [delta(step("s1", 2, "done")), delta(step("s9", 8, "blocked", { phase: "select", skill: null, label: null, blocker: "missing: selection" }))];
  assert.equal(stepRows(run(waiting)).at(-1)?.blocker, "missing: selection"); // still waiting for the person
  const answered = run([...waiting, delta(step("s10", 9, "done", { phase: "package" }))]);
  const select = stepRows(answered).find((r) => r.phase === "select");
  assert.equal(select?.status, "done");
  assert.equal(select?.blocker, null);
});

const withClaims = run([
  saved("a1", 1, "company-list", "Companies", { claims: [{ id: "c1", text: "Old claim", excerpt: { source_id: "pages/a", text: "first quote" } }] }),
  saved("a2", 1, "page-check", "Pages", { claims: [{ id: "c2", text: "Newest claim", excerpt: { source_id: "notes/inv-1", text: "mechanism text" } }, { id: "c3", text: "No quote", excerpt: null }] }),
]);

test("the Why panel starts on the latest claim with an excerpt, and shows a hint when there is nothing", () => {
  const v = whyView(withClaims, null);
  assert.equal(v.kind, "entries");
  if (v.kind !== "entries") return;
  assert.equal(v.title, "Latest claim");
  assert.equal(v.entries[0].heading, "Newest claim");
  assert.deepEqual(v.entries[0].excerpt, { sourceId: "notes/inv-1", text: "mechanism text" });
  assert.deepEqual(whyView(emptyTracker, null), { kind: "hint", text: WHY_HINT });
  assert.match(WHY_HINT, /Click a source chip/);
});

test("a clicked source or recommendation shows its excerpts, and says so when a source has none", () => {
  const v = whyView(withClaims, { title: "Recommendation INV-1", ids: ["notes/inv-1", "pat/US1"] });
  assert.equal(v.kind, "entries");
  if (v.kind !== "entries") return;
  assert.equal(v.entries[0].excerpt?.text, "mechanism text");
  assert.equal(v.entries[1].excerpt, null);
  assert.match(v.entries[1].missing, /No excerpt/);
  const opened = whyView({ ...withClaims, openClaim: "c1" }, null); // a clicked claim beats the default
  assert.equal(opened.kind === "entries" && opened.entries[0].heading, "Old claim");
});

test("a recommendation table with source chips, lists and a research chip parses and lists its chips", () => {
  const chip = (id: string, research = false) => ({ id: `${id}@1`, sourceId: id, label: `${id} v1`, research });
  const table = {
    columns: ["Next action", "Sources", "Missing information"],
    rows: [{ key: "INV-1", label: "INV-1", cells: [
      { state: "known", text: "Counsel review" },
      { state: "known", text: "2 cited", chips: [chip("notes/inv-1"), chip("pages/x", true)] },
      { state: "known", text: "the bias", items: ["the bias"] },
    ] }],
  };
  const parsed = parseTable(table);
  assert.ok(parsed);
  assert.deepEqual(rowChips(parsed.rows[0]).map((c) => [c.sourceId, c.research]), [["notes/inv-1", false], ["pages/x", true]]);
});


const chip = (over: Partial<SourceChip>): SourceChip => ({ id: "x@1", sourceId: "x", label: "x v1", research: false, ...over });

test("a research chip opens the artifact at its version and shows the artifact's name", () => {
  const names: Record<string, string> = { "matrix-1@1": "Competitor matrix", "findings-1@1": "Typed findings" };
  const nameOf = (id: string, v: number) => names[`${id}@${v}`] ?? null;
  const a = chipView(chip({ id: "matrix-1@1", sourceId: "matrix-1", label: "matrix-1 v1", research: true }), nameOf);
  assert.deepEqual(a.action, { kind: "artifact", id: "matrix-1", version: 1 });
  assert.equal(a.label, "Competitor matrix v1");
  const b = chipView(chip({ id: "findings-1@1", sourceId: "findings-1", label: "findings-1 v1", research: true }), nameOf);
  assert.equal(b.label, "Typed findings v1");
});

test("a research chip with no known name keeps its label; a source chip still opens the Why panel", () => {
  const research = chipView(chip({ id: "m@2", sourceId: "m", label: "m v2", research: true }));
  assert.deepEqual(research.action, { kind: "artifact", id: "m", version: 2 });
  assert.equal(research.label, "m v2");
  const source = chipView(chip({ id: "pub-7", sourceId: "pub-7", label: "pub-7" }));
  assert.deepEqual(source.action, { kind: "why", ids: ["pub-7"] });
});
