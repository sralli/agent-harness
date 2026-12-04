import assert from "node:assert/strict";
import { test } from "node:test";
import { AgUiClient } from "../../../app/(chat)/lib/client";
import { ChatController } from "../../../app/(chat)/lib/controller";
import type { RawInterrupt } from "../../../app/(chat)/lib/contract";
import { MockEndpoint } from "../../../app/(chat)/__tests__/mockEndpoint";
import { ChatEventSource } from "../chatEventSource";
import { TrackerController } from "../controller";
import { stepList, type RunHistoryView, type TrackerEvent } from "../model";

const raw: RawInterrupt = { id: "i1", reason: "question", message: "Which region?", metadata: { response_schema: { type: "object", properties: { region: { type: "string" } } } } };

function setup() {
  const mock = new MockEndpoint(raw);
  const client = new AgUiClient("http://api.test", mock.fetch, () => "tok");
  const chat = new ChatController(client, () => "id1");
  const order: string[] = [];
  const source = new ChatEventSource(async (id) => { order.push("history"); return client.history(id); }, (fn) => { order.push("observe"); return chat.observe(fn); });
  return { chat, source, order };
}

test("controller events reach the tracker source in order", async () => {
  const { chat, source } = setup();
  const seen: string[] = [];
  source.subscribe("run-from-server", (e) => seen.push(e.type));
  await chat.send("hi");
  assert.deepEqual(seen.slice(0, 2), ["RUN_STARTED", "STATE_SNAPSHOT"]);
  assert.equal(seen.at(-1), "RUN_FINISHED");
  assert.deepEqual(seen.filter((t) => t.startsWith("TEXT_")), ["TEXT_MESSAGE_START", "TEXT_MESSAGE_CONTENT", "TEXT_MESSAGE_CONTENT", "TEXT_MESSAGE_END"]);
});

test("unsubscribing stops delivery", async () => {
  const { chat, source } = setup();
  const seen: TrackerEvent[] = [];
  source.subscribe("r", (e) => seen.push(e))();
  await chat.send("hi");
  assert.equal(seen.length, 0);
});

test("the tracker loads history, then follows the chat's live events", async () => {
  const { chat, source, order } = setup();
  const tracker = new TrackerController(source);
  await tracker.start("run-from-server");
  assert.deepEqual(order, ["observe", "history"]);
  assert.deepEqual(stepList(tracker.snapshot).map((s) => s.step_id), ["s1"]);
  await chat.send("hi"); // the live snapshot reaches the tracker too
  assert.deepEqual(stepList(tracker.snapshot).map((s) => s.step_id), ["s1"]);
  tracker.stop();
});

test("observing does not change what the chat state does", async () => {
  const { chat, source } = setup();
  source.subscribe("r", () => undefined);
  await chat.send("hi");
  assert.equal(chat.snapshot.pending?.type, "question");
});

test("events the chat emits while history is loading are applied after it, in order", async () => {
  const mock = new MockEndpoint(raw);
  const client = new AgUiClient("http://api.test", mock.fetch, () => "tok");
  const chat = new ChatController(client, () => "id1");
  let release: (h: RunHistoryView) => void = () => undefined;
  const source = new ChatEventSource(() => new Promise<RunHistoryView>((r) => { release = r; }), (fn) => chat.observe(fn));
  const tracker = new TrackerController(source);
  const started = tracker.start("run-from-server");
  await chat.send("hi"); // the whole run streams while history is still in flight
  assert.deepEqual(stepList(tracker.snapshot), []);
  release({ steps: {} });
  await started;
  assert.deepEqual(stepList(tracker.snapshot).map((s) => s.step_id), ["s1"]); // from the buffered STATE_SNAPSHOT
  tracker.stop();
});

test("events of another run are dropped", () => {
  const listeners: ((e: TrackerEvent) => void)[] = [];
  const source = new ChatEventSource(async () => ({ steps: {} }), (fn) => { listeners.push(fn); return () => undefined; });
  const seen: string[] = [];
  source.subscribe("r1", (e) => seen.push(e.type));
  const emit = (e: object) => listeners.forEach((l) => l(e as TrackerEvent));
  emit({ type: "RUN_STARTED", runId: "r1" });
  emit({ type: "TEXT_MESSAGE_START" });
  emit({ type: "RUN_STARTED", runId: "r2" });
  emit({ type: "TEXT_MESSAGE_END" });
  emit({ type: "RUN_STARTED", runId: "r1" });
  emit({ type: "RUN_FINISHED" });
  assert.deepEqual(seen, ["RUN_STARTED", "TEXT_MESSAGE_START", "RUN_STARTED", "RUN_FINISHED"]);
});

const notYet = Object.assign(new Error("history failed (404)"), { status: 404 });

test("history waits for the run row: a 404 while the stream is live is retried, with no error shown", async () => {
  let calls = 0;
  const waits: number[] = [];
  const source = new ChatEventSource(
    async () => { calls += 1; if (calls < 3) throw notYet; return { steps: {}, mode: "fake" }; },
    () => () => undefined,
    async (ms) => { waits.push(ms); },
  );
  const tracker = new TrackerController(source);
  await tracker.start("r1");
  assert.equal(calls, 3);
  assert.deepEqual(waits, [200, 400]);
  assert.equal(tracker.snapshot.error, null);
  assert.equal(tracker.snapshot.mode, "fake");
  tracker.stop();
});

test("a history that never appears reads as empty, and other failures still show", async () => {
  const gone = new ChatEventSource(async () => { throw notYet; }, () => () => undefined, async () => undefined);
  const a = new TrackerController(gone);
  await a.start("r1");
  assert.equal(a.snapshot.error, null);
  a.stop();
  const broken = new ChatEventSource(async () => { throw Object.assign(new Error("history failed (500)"), { status: 500 }); }, () => () => undefined, async () => undefined);
  const b = new TrackerController(broken);
  await b.start("r1");
  assert.equal(b.snapshot.error, "history failed (500)");
  b.stop();
});

test("an earlier error is cleared by the next load or live event, and the earlier run stays until then", async () => {
  const src: { n: number } = { n: 0 };
  const listeners: ((e: TrackerEvent) => void)[] = [];
  const source = new ChatEventSource(
    async () => { src.n += 1; if (src.n === 1) throw Object.assign(new Error("history failed (500)"), { status: 500 }); return { steps: { s1: { step_id: "s1", seq: 1, status: "done" } } }; },
    (fn) => { listeners.push(fn); return () => undefined; },
    async () => undefined,
  );
  const tracker = new TrackerController(source);
  await tracker.start("r1");
  assert.equal(tracker.snapshot.error, "history failed (500)");
  await tracker.start("r2");
  assert.equal(tracker.snapshot.error, null);
  assert.deepEqual(stepList(tracker.snapshot).map((s) => s.step_id), ["s1"]);
  tracker.stop();
});
