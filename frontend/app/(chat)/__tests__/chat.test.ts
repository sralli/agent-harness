import assert from "node:assert/strict";
import { test } from "node:test";
import { AgUiClient } from "../lib/client";
import { ChatController, type SavedSession, type SessionStore } from "../lib/controller";
import { ROUTES, toInterrupt, type AgUiEvent, type ApprovalInterrupt, type QuestionInterrupt, type RawInterrupt } from "../lib/contract";
import { parseSession } from "../lib/session";
import { reduce, initialState, exchanges, recheckOff, type ChatState } from "../lib/chatState";
import { buildAnswer, fieldsFromSchema } from "../lib/resume";
import { cellText } from "../../../components/cards/tables";
import { MockEndpoint } from "./mockEndpoint";

// What WP02 sends: RUN_FINISHED.outcome.interrupts[], card fields in metadata.
const rawQuestion: RawInterrupt = {
  id: "i1", reason: "question", message: "Which region?",
  metadata: { run_id: "run-from-server", response_schema: { type: "object", required: ["region"], properties: { region: { type: "string", enum: ["US", "UK"] } } } },
};
const rawApproval: RawInterrupt = {
  id: "i2", reason: "approval", message: "Approve send?",
  metadata: { run_id: "run-from-server", approval_id: "a1", fingerprint: "fp1", tool: "packets.request_send",
    recipient: "counsel@firm.example", packet_id: "pk1", packet_version: 3, args: { subject: "Packet" } },
};
const question = toInterrupt(rawQuestion) as QuestionInterrupt;
const approval = toInterrupt(rawApproval) as ApprovalInterrupt;

function memoryStore(): SessionStore & { value: SavedSession | null } {
  return { value: null, load() { return this.value; }, save(v) { this.value = v; } };
}
let n = 0;
function setup(interrupt: RawInterrupt, store = memoryStore()) {
  const mock = new MockEndpoint(interrupt);
  const client = new AgUiClient("http://api.test", mock.fetch, () => "tok");
  const make = () => new ChatController(client, store, () => `id${++n}`);
  return { mock, store, controller: make(), make };
}

test("answering a question card resumes the paused run", async () => {
  const { mock, controller } = setup(rawQuestion);
  await controller.send("hi");
  assert.equal(controller.snapshot.pending?.type, "question");
  assert.equal(controller.snapshot.agent, "research"); // badge from the newest step
  const runId = controller.snapshot.runId;
  const fields = fieldsFromSchema(question.responseSchema);
  const built = buildAnswer(fields, { region: "UK" });
  assert.ok(built.ok);
  await controller.answer(question, built.answer);
  assert.deepEqual(mock.resumes, [{ kind: "answer", interruptId: "i1", answer: { region: "UK" } }]);
  assert.deepEqual(mock.requests.at(-1)?.resume?.map((r) => [r.interruptId, r.status]), [["i1", "resolved"]]); // matched by interrupt id
  assert.equal(controller.snapshot.runId, runId); // same run, not a new one
  assert.equal(controller.snapshot.pending, null);
  assert.equal(controller.snapshot.messages.at(-1)?.content, "Thanks, continuing.");
});

test("a required question field left empty is reported, not guessed", () => {
  const r = buildAnswer(fieldsFromSchema(question.responseSchema), {});
  assert.deepEqual(r, { ok: false, missing: ["region"] });
});

for (const [name, run, expected] of [
  ["approve", (c: ChatController) => c.approve(approval), { decision: "approve" }],
  ["reject", (c: ChatController) => c.reject(approval), { decision: "reject" }],
  ["edit", (c: ChatController) => c.edit(approval, "other@firm.example", { subject: "New" }),
    { decision: "edit", editedArgs: { recipient: "other@firm.example", args: { subject: "New" } } }],
] as const) {
  test(`${name} sends the right resume payload`, async () => {
    const { mock, controller } = setup(rawApproval);
    await controller.send("send it");
    await run(controller);
    assert.deepEqual(mock.resumes, [
      { kind: "approval", interruptId: "i2", approvalId: "a1", fingerprint: "fp1", ...expected },
    ]);
  });
}

test("a reload mid-run reconnects, shows history and the pending card, and runs nothing", async () => {
  const { mock, store, make } = setup(rawQuestion);
  const before = make();
  await before.send("hi"); // run pauses on the question; the session is saved
  const reloaded = make(); // fresh controller = fresh page, same store and server
  const runsBefore = mock.requests.length;
  await reloaded.restore();
  assert.equal(Object.keys(reloaded.snapshot.steps).length, 1);
  assert.equal(reloaded.snapshot.agent, "research");
  assert.deepEqual(reloaded.snapshot.pending, question);
  assert.equal(mock.requests.length, runsBefore + 1);
  assert.deepEqual(mock.requests.at(-1)?.messages, []);
  assert.equal(mock.requests.at(-1)?.resume, undefined); // never answers the card by itself
  assert.equal(store.value?.pending, true);
  // and the restored card can still resume the same run
  await reloaded.answer(question, { region: "US" });
  assert.equal(mock.resumes.length, 1);
});

test("a reload with no open card loads history only and starts no run", async () => {
  const { mock, store, make } = setup(rawQuestion);
  store.save({ threadId: "t", runId: "r", pending: false });
  const c = make();
  await c.restore();
  assert.equal(mock.requests.length, 0);
  assert.equal(Object.keys(c.snapshot.steps).length, 1);
});

test("routes match WP01 and WP02", () => {
  assert.equal(ROUTES.login, "/auth/login");
  assert.equal(ROUTES.register, "/auth/register");
  assert.equal(ROUTES.agent, "/agui");
});

test("an interrupt missing card fields shows an error, not a guessed card", () => {
  assert.equal(toInterrupt({ id: "x", reason: "approval", metadata: { tool: "t" } }), null);
  const s = reduce(initialState, {
    type: "RUN_FINISHED", threadId: "t", runId: "r",
    outcome: { type: "interrupt", interrupts: [{ id: "x", reason: "approval" }] },
  });
  assert.equal(s.pending, null);
  assert.match(s.error ?? "", /cannot show/);
});

test("STATE_DELTA adds steps and moves the badge to the newest step's agent", () => {
  let s = reduce(initialState, { type: "STATE_SNAPSHOT", snapshot: { steps: { a: { step_id: "a", seq: 1, phase: "scope", status: "done", agent: "research" } } } });
  s = reduce(s, { type: "STATE_DELTA", delta: [{ op: "add", path: "/steps/b", value: { step_id: "b", seq: 2, phase: "intake", status: "running", agent: "patent" } }] });
  assert.equal(s.agent, "patent");
  assert.equal(Object.keys(s.steps).length, 2);
});

test("requests carry the bearer token", async () => {
  const seen: (string | undefined)[] = [];
  const client = new AgUiClient("", async (_u, init) => {
    seen.push((init?.headers as Record<string, string>).Authorization);
    return new Response("nope", { status: 401 });
  }, () => "tok");
  await assert.rejects(client.send("t", "r", []));
  assert.deepEqual(seen, ["Bearer tok"]);
});

test("a failed stream becomes an error in state, not a crash", async () => {
  const client = new AgUiClient("", async () => new Response("x", { status: 500 }), () => null);
  const c = new ChatController(client, memoryStore(), () => `e${++n}`);
  await c.send("hi");
  assert.match(c.snapshot.error ?? "", /500/);
  assert.equal(c.snapshot.running, false);
});

test("missing table values show as Unknown or Unverified, never blank", () => {
  assert.equal(cellText({ state: "unknown" }), "Unknown");
  assert.equal(cellText({ state: "unverified" }), "Unverified");
  assert.equal(cellText({ state: "known", text: "60 GHz" }), "60 GHz");
});

const withMeta = (m: Record<string, unknown>): RawInterrupt => ({ id: "q", reason: "question", message: "Q?", metadata: m });
for (const [name, schema] of [
  ["no properties", {}],
  ["a non-object schema", { type: "string" }],
  ["an anyOf property", { type: "object", properties: { a: { anyOf: [{ type: "string" }, { type: "null" }] } } }],
  ["an array property", { type: "object", properties: { a: { type: "array" } } }],
  ["a property without type", { type: "object", properties: { a: {} } }],
  ["a non-string enum", { type: "object", properties: { a: { type: "string", enum: [1] } } }],
  ["a non-string required list", { type: "object", properties: {}, required: [1] }],
] as const) {
  test(`toInterrupt refuses a response_schema with ${name}`, () => {
    assert.equal(toInterrupt(withMeta({ response_schema: schema })), null);
  });
}

test("toInterrupt refuses approval args that are missing or not all strings", () => {
  const ok = rawApproval.metadata as Record<string, unknown>;
  assert.ok(toInterrupt({ ...rawApproval, metadata: ok }));
  const noArgs = Object.fromEntries(Object.entries(ok).filter(([k]) => k !== "args"));
  assert.equal(toInterrupt({ ...rawApproval, metadata: noArgs }), null);
  assert.equal(toInterrupt({ ...rawApproval, metadata: { ...ok, args: { n: 1 } } }), null);
  assert.equal(toInterrupt({ ...rawApproval, metadata: { ...ok, args: { o: {} } } }), null);
});

test("an unreadable saved session becomes an error in state, not a silent empty chat", async () => {
  const store: SessionStore = { load() { return parseSession("{not json"); }, save() {} };
  const c = new ChatController(new AgUiClient("", async () => new Response("x"), () => null), store, () => "id");
  await c.restore();
  assert.match(c.snapshot.error ?? "", /unreadable/);
});

test("parseSession refuses an old-shape value", () => {
  assert.throws(() => parseSession(JSON.stringify({ threadId: "t", runId: "r" })), /unreadable/);
  assert.deepEqual(parseSession(JSON.stringify({ threadId: "t", runId: "r", pending: false })), { threadId: "t", runId: "r", pending: false });
});

test("sign-in refuses a 200 with no access_token", async () => {
  const { signIn } = await import("../lib/client");
  await assert.rejects(signIn("", async () => Response.json({}), "a@b.c", "pw"), /no token/);
});

test("a table event is kept on the turn of the run that sent it; a malformed one is dropped", () => {
  const table = { columns: ["Domains"], rows: [{ key: "A", label: "A", cells: [{ state: "unknown" }] }] };
  const bad = { columns: ["x"], rows: [{ key: "A", label: "A", cells: [] }] };
  const user = (id: string): AgUiEvent => ({ type: "MESSAGES_SNAPSHOT", messages: [{ id, role: "user", content: id }] }) as AgUiEvent;
  const run = (s: ChatState, id: string, name: string, value: unknown): ChatState =>
    [user(`u-${id}`), { type: "RUN_STARTED", threadId: "t", runId: id }, { type: "CUSTOM", name, value }].reduce((st, e) => reduce(st, e as AgUiEvent), s);
  const first = run(initialState, "r1", "table.competitors", table);
  const second = run(first, "r2", "table.recommendations", table);
  assert.equal(second.turns[0].competitors?.rows[0].key, "A"); // still under the research turn
  assert.equal(second.turns[0].recommendations, null);
  assert.equal(second.turns[1].recommendations?.rows[0].key, "A");
  assert.equal(second.turns[1].competitors, null);
  assert.equal(run(initialState, "r3", "table.competitors", bad).turns[0].competitors, null);
});

test("each run becomes a turn with its own tracker, and a resumed run keeps its turn", () => {
  const send = (s: ChatState, text: string): ChatState => ({ ...s, messages: [...s.messages, { id: `u-${text}`, role: "user", content: text }] });
  let s = send(initialState, "research");
  s = reduce(s, { type: "RUN_STARTED", threadId: "t", runId: "r1" });
  s = reduce(s, { type: "CUSTOM", name: "tool.call", value: { call_key: "k1", tool: "pages.fetch", step_id: "x", outcome: "ok", args_summary: "" } });
  s = reduce(s, { type: "TEXT_MESSAGE_START", messageId: "m1", role: "assistant" });
  s = reduce(s, { type: "TEXT_MESSAGE_CONTENT", messageId: "m1", delta: "done" });
  s = reduce(s, { type: "RUN_FINISHED", threadId: "t", runId: "r1" });
  s = send(s, "/recheck");
  s = reduce(s, { type: "RUN_STARTED", threadId: "t", runId: "r2" });
  s = reduce(s, { type: "RUN_STARTED", threadId: "t", runId: "r2" }); // a resume of the same run
  assert.deepEqual(s.turns.map((t) => [t.runId, t.userMessageId, t.tracker.calls.length]), [["r1", "u-research", 1], ["r2", "u-/recheck", 0]]);
  const ex = exchanges(s);
  assert.deepEqual(ex.map((e) => [e.user?.content, e.turn?.runId, e.replies.map((m) => m.content)]), [["research", "r1", ["done"]], ["/recheck", "r2", []]]);
});

test("the recheck buttons are off while a run streams and while a card waits for an answer", () => {
  assert.equal(recheckOff(initialState), false);
  assert.equal(recheckOff({ ...initialState, running: true }), true);
  assert.equal(recheckOff({ ...initialState, pending: question }), true);
  assert.equal(recheckOff({ ...initialState, pending: approval }), true);
});

test("a new message carries the recent conversation, like any AG-UI client", async () => {
  const { mock, controller } = setup(rawQuestion);
  await controller.send("hi");
  await controller.send("go ahead");
  const sent = mock.requests.at(-1)?.messages ?? [];
  assert.equal(sent.at(-1)?.content, "go ahead");
  assert.equal(sent.at(-1)?.role, "user");
  assert.equal(sent[0]?.content, "hi"); // the earlier turn travels with it
  assert.ok(sent.length <= 7); // six earlier turns at most, plus the new one
});
