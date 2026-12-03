import assert from "node:assert/strict";
import { test } from "node:test";
import { AgUiClient } from "../lib/client";
import { ChatController, type SessionStore } from "../lib/controller";
import type { ApprovalInterrupt, QuestionInterrupt } from "../lib/contract";
import { buildAnswer, fieldsFromSchema } from "../lib/resume";
import { cellText } from "../../../components/cards/tables";
import { MockEndpoint } from "./mockEndpoint";

const question: QuestionInterrupt = {
  id: "i1", type: "question", question: "Which region?",
  responseSchema: { type: "object", required: ["region"], properties: { region: { type: "string", enum: ["US", "UK"] } } },
};
const approval: ApprovalInterrupt = {
  id: "i2", type: "approval", approvalId: "a1", fingerprint: "fp1", tool: "packets.request_send",
  recipient: "counsel@firm.example", packetId: "pk1", packetVersion: 3, args: { subject: "Packet" },
};

function memoryStore(): SessionStore & { value: { threadId: string; runId: string } | null } {
  return { value: null, load() { return this.value; }, save(v) { this.value = v; } };
}
let n = 0;
function setup(interrupt: QuestionInterrupt | ApprovalInterrupt, store = memoryStore()) {
  const mock = new MockEndpoint(interrupt);
  const client = new AgUiClient("http://api.test", mock.fetch, () => "tok");
  const make = () => new ChatController(client, store, () => `id${++n}`);
  return { mock, store, controller: make(), make };
}

test("answering a question card resumes the paused run", async () => {
  const { mock, controller } = setup(question);
  await controller.send("hi");
  assert.equal(controller.snapshot.pending?.type, "question");
  assert.equal(controller.snapshot.agent, "research");
  const runId = controller.snapshot.runId;
  const fields = fieldsFromSchema(question.responseSchema);
  const built = buildAnswer(fields, { region: "UK" });
  assert.ok(built.ok);
  await controller.answer(question, built.answer);
  assert.deepEqual(mock.resumes, [{ kind: "answer", interruptId: "i1", answer: { region: "UK" } }]);
  assert.equal(mock.requests.at(-1)?.runId, runId); // same run, not a new one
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
    const { mock, controller } = setup(approval);
    await controller.send("send it");
    await run(controller);
    assert.deepEqual(mock.resumes, [
      { kind: "approval", interruptId: "i2", approvalId: "a1", fingerprint: "fp1", ...expected },
    ]);
  });
}

test("a reload mid-run reconnects and shows history and the pending card", async () => {
  const { mock, store, make } = setup(question);
  const before = make();
  await before.send("hi"); // run pauses on the question; the session is saved
  const reloaded = make(); // fresh controller = fresh page, same store and server
  await reloaded.restore();
  assert.equal(reloaded.snapshot.steps.length, 1);
  assert.deepEqual(reloaded.snapshot.messages.map((m) => m.content), ["hi", "Which region?"]);
  assert.equal(reloaded.snapshot.agent, "research");
  assert.deepEqual(reloaded.snapshot.pending, question);
  assert.equal(store.value?.runId, before.snapshot.runId);
  // and the restored card can still resume the same run
  await reloaded.answer(question, { region: "US" });
  assert.equal(mock.resumes.length, 1);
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
