import assert from "node:assert/strict";
import { test } from "node:test";
import { AgUiClient } from "../lib/client";
import { ChatController, type SavedSession, type SessionStore } from "../lib/controller";
import type { AgUiEvent } from "../lib/contract";
import { initialState, reduce, type ChatState } from "../lib/chatState";
import { repairMarkdown } from "../lib/markdownRepair";
import { BACKLOG, FAST_WORD_MS, WORD_MS, nextCut, revealed, wordDelay } from "../lib/smoothText";
import { distanceFromBottom, followAfterScroll, showLatestButton } from "../lib/stickToBottom";

const run = (events: AgUiEvent[], from: ChatState = initialState): ChatState => events.reduce(reduce, from);
const frame = (data: AgUiEvent[]): string => data.map((e) => `data: ${JSON.stringify(e)}\n\n`).join("");
const STARTED: AgUiEvent = { type: "RUN_STARTED", threadId: "t", runId: "r1" };

test("words of one message are appended in order and the message is marked streaming until its end", () => {
  const started = run([STARTED, { type: "TEXT_MESSAGE_START", messageId: "m1", role: "assistant" }]);
  assert.equal(started.streamingId, "m1");
  const mid = run([{ type: "TEXT_MESSAGE_CONTENT", messageId: "m1", delta: "Two " }, { type: "TEXT_MESSAGE_CONTENT", messageId: "m1", delta: "vendors" }], started);
  assert.equal(mid.messages[0].content, "Two vendors");
  assert.equal(mid.streamingId, "m1");
  const done = run([{ type: "TEXT_MESSAGE_END", messageId: "m1" }], mid);
  assert.equal(done.streamingId, null);
  assert.equal(done.messages[0].content, "Two vendors");
});

test("run.stopped marks the turn, and the finished run keeps the text so far", () => {
  const s = run([
    STARTED, { type: "TEXT_MESSAGE_START", messageId: "m1", role: "assistant" }, { type: "TEXT_MESSAGE_CONTENT", messageId: "m1", delta: "Half an" },
    { type: "CUSTOM", name: "run.stopped", value: { run_id: "r1" } }, { type: "RUN_FINISHED", threadId: "t", runId: "r1" },
  ]);
  assert.equal(s.turns[0].stopped, true);
  assert.equal(s.running, false);
  assert.equal(s.streamingId, null);
  assert.equal(s.messages[0].content, "Half an");
});

test("a run error ends the streaming message too", () => {
  const s = run([STARTED, { type: "TEXT_MESSAGE_START", messageId: "m1", role: "assistant" }, { type: "RUN_ERROR", message: "boom" }]);
  assert.equal(s.streamingId, null);
  assert.equal(s.error, "boom");
});

test("the report event carries the citations and follow-ups the page draws", () => {
  const report = {
    title: "Research run report", agent: "research", overview: "Prices differ [1].", findings: [{ id: "F1", text: "Prices differ", kind: "conflict", sources: [] }],
    stats: { steps: 1, tool_calls: 2, outputs: 1, unverified: 0 }, follow_ups: [{ label: "Which is current?", prompt: "Research which price is current" }], caveats: [], citations: [{ n: 1, finding_id: "F1" }],
  };
  const s = run([STARTED, { type: "CUSTOM", name: "report.ready", value: report }]);
  assert.deepEqual(s.turns[0].report?.citations, [{ n: 1, finding_id: "F1" }]);
  assert.equal(s.turns[0].report?.follow_ups.length, 1);
});

// A fetch whose stream sends its first frames and then waits until the request is aborted.
function hangingFetch(first: AgUiEvent[], reconnect: AgUiEvent[] = []) {
  const calls: { url: string; method: string }[] = [];
  const fetchFn = async (url: string, init?: RequestInit): Promise<Response> => {
    calls.push({ url, method: init?.method ?? "GET" });
    if (url.endsWith("/stop")) return new Response(null, { status: 204 });
    if (calls.filter((c) => c.url.endsWith("/agui")).length > 1) return new Response(frame([STARTED, ...reconnect]), { status: 200, headers: { "Content-Type": "text/event-stream" } });
    const signal = init?.signal;
    const body = new ReadableStream<Uint8Array>({
      start(c) {
        c.enqueue(new TextEncoder().encode(frame(first)));
        signal?.addEventListener("abort", () => c.error(new DOMException("aborted", "AbortError")));
      },
    });
    return new Response(body, { status: 200, headers: { "Content-Type": "text/event-stream" } });
  };
  return { fetchFn, calls };
}

const SELECTION: AgUiEvent = {
  type: "RUN_FINISHED", threadId: "t", runId: "r1",
  outcome: { type: "interrupt", interrupts: [{ id: "select-r1", reason: "question", message: "Pick one", metadata: { run_id: "r1", response_schema: { type: "object", properties: { first: { type: "string", enum: ["INV-1"] } } } } }] },
};

// A server that streams `first`, keeps the stream open until /stop is called, then sends `closing` and ends it.
function stoppableFetch(first: AgUiEvent[], closing: AgUiEvent[]) {
  const calls: { url: string; method: string; body: string }[] = [];
  let finish: () => void = () => undefined;
  const fetchFn = async (url: string, init?: RequestInit): Promise<Response> => {
    calls.push({ url, method: init?.method ?? "GET", body: String(init?.body ?? "") });
    if (url.endsWith("/stop")) { finish(); return new Response(null, { status: 204 }); }
    if (calls.filter((c) => c.url.endsWith("/agui")).length > 1) { // a reconnect after the first request
      return new Response(frame([STARTED, ...closing]), { status: 200, headers: { "Content-Type": "text/event-stream" } });
    }
    const body = new ReadableStream<Uint8Array>({
      start(c) {
        c.enqueue(new TextEncoder().encode(frame(first)));
        finish = () => { c.enqueue(new TextEncoder().encode(frame(closing))); c.close(); };
        init?.signal?.addEventListener("abort", () => c.error(new DOMException("aborted", "AbortError")));
      },
    });
    return new Response(body, { status: 200, headers: { "Content-Type": "text/event-stream" } });
  };
  return { fetchFn, calls };
}
const memoryStore = (): SessionStore & { saved: SavedSession[] } => {
  const saved: SavedSession[] = [];
  return { saved, load: () => null, save: (v) => { saved.push(v); } };
};
const newController = (fetchFn: (url: string, init?: RequestInit) => Promise<Response>, store: SessionStore = memoryStore()) => {
  let n = 0;
  const controller = new ChatController(new AgUiClient("http://api.test", fetchFn, () => "tok"), store, () => `id${++n}`);
  controller.stopWaitMs = 40;
  return controller;
};
const waitFor = async (ok: () => boolean) => { for (let i = 0; i < 100 && !ok(); i++) await new Promise((r) => setTimeout(r, 5)); };
const WORKING: AgUiEvent[] = [STARTED, { type: "TEXT_MESSAGE_START", messageId: "m1", role: "assistant" }, { type: "TEXT_MESSAGE_CONTENT", messageId: "m1", delta: "Working on" }];

test("Stop tells the server and takes the server's own closing events, keeping the partial text", async () => {
  const { fetchFn, calls } = stoppableFetch(WORKING, [{ type: "CUSTOM", name: "run.stopped", value: { run_id: "r1" } }, { type: "RUN_FINISHED", threadId: "t", runId: "r1", outcome: { type: "success" } }]);
  const controller = newController(fetchFn);
  const sending = controller.send("research");
  await waitFor(() => controller.snapshot.messages.at(-1)?.content === "Working on");
  assert.equal(controller.snapshot.running, true);
  await controller.stop();
  await sending;
  const s = controller.snapshot;
  assert.equal(s.running, false);
  assert.equal(s.error, null);
  assert.equal(s.turns[0].stopped, true);
  assert.equal(s.messages.at(-1)?.content, "Working on");
  assert.ok(calls.some((c) => c.method === "POST" && c.url.endsWith("/agui/runs/r1/stop")));
  assert.equal(calls.filter((c) => c.url.endsWith("/agui")).length, 1); // nothing was invented: no second request was needed
});

test("Stop while a selection card is waiting on the server keeps the card, saved as pending, and typed text is not its answer", async () => {
  const store = memoryStore();
  const { fetchFn, calls } = stoppableFetch(WORKING, [{ type: "CUSTOM", name: "run.stopped", value: { run_id: "r1" } }, SELECTION]);
  const controller = newController(fetchFn, store);
  const sending = controller.send("Review our patent disclosures");
  await waitFor(() => controller.snapshot.messages.at(-1)?.content === "Working on");
  await controller.stop();
  await sending;
  const s = controller.snapshot;
  assert.equal(s.running, false);
  assert.equal(s.pending?.id, "select-r1"); // the card the server still holds is shown
  assert.equal(store.saved.at(-1)?.pending, true); // and a reload reconnects to it
  assert.equal(calls.filter((c) => c.url.endsWith("/agui")).length, 1);
  // the page passes canSend = !blocked, and `blocked` holds while a card is open, so the box cannot send text as an answer
});

test("when the server does not close the stream after Stop, the page asks the server how the run stands", async () => {
  const { fetchFn, calls } = hangingFetch(WORKING, [SELECTION]);
  const controller = newController(fetchFn);
  const sending = controller.send("research");
  await waitFor(() => controller.snapshot.messages.at(-1)?.content === "Working on");
  await controller.stop();
  await sending;
  assert.equal(controller.snapshot.pending?.id, "select-r1"); // taken from the server's reconnect answer
  assert.equal(controller.snapshot.running, false);
  assert.equal(calls.filter((c) => c.url.endsWith("/agui")).length, 2);
});

test("a stream that ends with no closing event becomes Connection lost and unlocks the composer", async () => {
  const fetchFn = async (): Promise<Response> => new Response(frame(WORKING), { status: 200, headers: { "Content-Type": "text/event-stream" } });
  const controller = newController(fetchFn);
  await controller.send("research");
  assert.equal(controller.snapshot.running, false);
  assert.equal(controller.snapshot.error, "Connection lost");
});

test("Stop does nothing while an answer is being processed", async () => {
  const { fetchFn, calls } = stoppableFetch(WORKING, [{ type: "RUN_FINISHED", threadId: "t", runId: "r1", outcome: { type: "success" } }]);
  const controller = newController(fetchFn);
  const sending = controller.send("research");
  await waitFor(() => controller.snapshot.messages.at(-1)?.content === "Working on");
  (controller as unknown as { state: ChatState }).state = { ...controller.snapshot, answering: true };
  await controller.stop();
  assert.ok(!calls.some((c) => c.url.endsWith("/stop")));
  (controller as unknown as { state: ChatState }).state = { ...controller.snapshot, answering: false };
  await controller.stop();
  await sending;
});

test("the page redraws once per frame however many words arrived", () => {
  const frames: (() => void)[] = [];
  const client = new AgUiClient("http://api.test", async () => new Response(null), () => null);
  const controller = new ChatController(client, memoryStore(), () => "id", (f) => frames.push(f));
  let draws = 0;
  controller.subscribe(() => draws++);
  const apply = (e: AgUiEvent) => (controller as unknown as { apply: (e: AgUiEvent) => void }).apply(e);
  apply(STARTED);
  apply({ type: "TEXT_MESSAGE_START", messageId: "m1", role: "assistant" });
  for (const w of ["a ", "b ", "c "]) apply({ type: "TEXT_MESSAGE_CONTENT", messageId: "m1", delta: w });
  assert.equal(draws, 0);
  assert.equal(controller.snapshot.messages[0].content, "a b c "); // the state itself is always current
  frames.splice(0).forEach((f) => f());
  assert.equal(draws, 1);
});

test("the reveal takes one word at a time, faster when much waits", () => {
  const text = "Two vendors differ on price.";
  assert.equal(nextCut(text, 0), "Two ".length);
  assert.equal(nextCut(text, 4), "Two vendors ".length);
  assert.equal(nextCut("one two", 4), "one two".length); // the end of what arrived: shown whole
  assert.equal(nextCut("one tw", 4), "one tw".length); // a half word is held until its space or the end
  assert.equal(revealed(text, 4), "Two ");
  assert.equal(wordDelay(10), WORD_MS);
  assert.equal(wordDelay(BACKLOG + 1), FAST_WORD_MS);
});

test("following stops when the person scrolls up and the latest button waits for 96 px", () => {
  const at = (top: number) => ({ scrollTop: top, scrollHeight: 1000, clientHeight: 500 });
  assert.equal(distanceFromBottom(at(500)), 0);
  assert.equal(followAfterScroll(at(300), true, true), false); // the person scrolled up
  assert.equal(followAfterScroll(at(300), true, false), true); // a scroll the page made itself keeps following
  assert.equal(followAfterScroll(at(490), false, true), true); // back at the bottom: follow again
  assert.equal(showLatestButton(at(300), false), true); // 200 px up
  assert.equal(showLatestButton(at(450), false), false); // 50 px: not yet
  assert.equal(showLatestButton(at(450), true), true); // already shown: stays until under 24 px
  assert.equal(showLatestButton(at(490), true), false);
});

test("half-written markdown is closed before it is drawn", () => {
  assert.equal(repairMarkdown("Prices are **high"), "Prices are **high**");
  assert.equal(repairMarkdown("Use `pages"), "Use `pages`");
  assert.equal(repairMarkdown("Intro\n\n| a | b |\n|---|---|\n| 1 | 2"), "Intro\n\n| a | b |\n|---|---|");
  assert.equal(repairMarkdown("Prices differ [1"), "Prices differ ");
  assert.equal(repairMarkdown("See [the page](https://x.example/pa"), "See [the page]");
  assert.equal(repairMarkdown("```js\nlet a = 1"), "```js\nlet a = 1\n```");
  assert.equal(repairMarkdown("All **done** and `ok` [1]."), "All **done** and `ok` [1].");
});

test("an open card stays visible when the run that answered it is rejected", async () => {
  const rejected: AgUiEvent[] = [{ type: "RUN_STARTED", threadId: "t", runId: "r1" }, { type: "RUN_ERROR", message: "choose a candidate on the card above" }];
  let s: ChatState = reduce(initialState, { type: "RUN_STARTED", threadId: "t", runId: "r1" });
  s = reduce(s, SELECTION);
  assert.equal(s.pending?.id, "select-r1");
  for (const e of rejected) s = reduce(s, e);
  assert.equal(s.pending?.id, "select-r1"); // RUN_STARTED no longer clears it
  assert.equal(s.error, "choose a candidate on the card above");
  assert.equal(reduce(s, { type: "RUN_FINISHED", threadId: "t", runId: "r1", outcome: { type: "success" } }).pending, null); // the server's own end says it is closed
});

test("a second answer to the same card is not sent while the first is processed", async () => {
  const { fetchFn, calls } = stoppableFetch(WORKING, []);
  const controller = newController(fetchFn);
  const pending = reduce(initialState, SELECTION).pending;
  (controller as unknown as { state: ChatState }).state = { ...initialState, threadId: "t", runId: "r1", pending, answering: true };
  await controller.answer(pending as never, { first: "INV-1" });
  assert.equal(calls.length, 0); // nothing went to the server
});

test("after Stop, a recovery that reconnects on a thread with nothing open adds no empty turn", async () => {
  const { fetchFn, calls } = hangingFetch(WORKING, [{ type: "RUN_FINISHED", threadId: "t", runId: "r2", outcome: { type: "success" } }]);
  const withNewRun = async (url: string, init?: RequestInit): Promise<Response> => {
    const res = await fetchFn(url, init);
    if (calls.filter((c) => c.url.endsWith("/agui")).length < 2) return res;
    const text = (await res.text()).replaceAll('"runId":"r1"', '"runId":"r2"'); // the server names a fresh run for the reconnect
    return new Response(text, { status: 200, headers: { "Content-Type": "text/event-stream" } });
  };
  const controller = newController(withNewRun);
  const sending = controller.send("research");
  await waitFor(() => controller.snapshot.messages.at(-1)?.content === "Working on");
  await controller.stop();
  await sending;
  assert.equal(calls.filter((c) => c.url.endsWith("/agui")).length, 2);
  assert.deepEqual(controller.snapshot.turns.map((t) => t.runId), ["r1"]); // no empty turn for r2
  assert.equal(controller.snapshot.running, false);
});
