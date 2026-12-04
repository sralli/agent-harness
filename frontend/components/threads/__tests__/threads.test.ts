import assert from "node:assert/strict";
import { test } from "node:test";
import { AgUiClient, HttpError } from "../../../app/(chat)/lib/client";
import { exchanges } from "../../../app/(chat)/lib/chatState";
import { ChatController } from "../../../app/(chat)/lib/controller";
import { ROUTES, type RawThread, type StoredTurn, type ThreadMessages } from "../../../app/(chat)/lib/contract";
import { ThreadsController } from "../controller";
import { listed, parseThread, relativeTime, threadIdOf, threadPath } from "../model";

const NOW = Date.parse("2026-12-04T12:00:00Z");
const row = (id: string, title: string, status: RawThread["status"] = "done", minutesAgo = 5): RawThread => ({
  id, title, status, agent: "research", created_at: new Date(NOW - 60 * 60_000).toISOString(), updated_at: new Date(NOW - minutesAgo * 60_000).toISOString(),
});

/** A server that keeps a list of chats for one person; another person's id is a 404. */
function server(rows: RawThread[], messages: Record<string, ThreadMessages> = {}) {
  const calls: string[] = [];
  const fetch = async (url: string, init?: RequestInit): Promise<Response> => {
    const path = url.replace("http://api.test", "");
    const method = init?.method ?? "GET";
    calls.push(`${method} ${path}`);
    if (path === ROUTES.threads && method === "GET") return Response.json(rows);
    if (path === ROUTES.threads && method === "POST") {
      const made = row(`new-${rows.length}`, "New chat", "new", 0);
      rows.unshift(made);
      return Response.json(made, { status: 201 });
    }
    const one = /^\/threads\/([^/]+)$/.exec(path);
    if (one && method === "PATCH") {
      const found = rows.find((r) => r.id === one[1]);
      if (!found) return new Response("{}", { status: 404 });
      found.title = (JSON.parse(String(init?.body)) as { title: string }).title;
      return Response.json(found);
    }
    if (one && method === "DELETE") {
      const at = rows.findIndex((r) => r.id === one[1]);
      if (at < 0) return new Response("{}", { status: 404 });
      rows.splice(at, 1);
      return new Response(null, { status: 204 });
    }
    const msgs = /^\/threads\/([^/]+)\/messages$/.exec(path);
    if (msgs) return messages[msgs[1]] ? Response.json(messages[msgs[1]]) : new Response("{}", { status: 404 });
    if (path.endsWith("/history")) return Response.json({ run_id: "x", steps: {} });
    return new Response("{}", { status: 404 });
  };
  return { fetch, calls };
}
const clientOf = (fetch: (u: string, i?: RequestInit) => Promise<Response>) => new AgUiClient("http://api.test", fetch, () => "tok");

test("the list shows the person's chats as the server ordered them, with title, time and status", async () => {
  const { fetch } = server([row("a", "Occupancy sensing", "done", 5), row("b", "Review patents", "waiting", 90)]);
  const list = new ThreadsController(clientOf(fetch));
  await list.refresh();
  assert.deepEqual(list.snapshot.threads.map((t) => [t.id, t.title, t.status]), [["a", "Occupancy sensing", "done"], ["b", "Review patents", "waiting"]]);
  assert.equal(relativeTime(list.snapshot.threads[0].updatedAt, NOW), "5 min");
  assert.equal(relativeTime(list.snapshot.threads[1].updatedAt, NOW), "1 h");
  assert.equal(list.snapshot.loaded, true);
});

test("relative times read as now, minutes, hours, yesterday and a date", () => {
  assert.equal(relativeTime(NOW - 20_000, NOW), "Now");
  assert.equal(relativeTime(NOW - 26 * 60 * 60_000, NOW), "Yesterday");
  assert.match(relativeTime(NOW - 30 * 24 * 60 * 60_000, NOW), /^[A-Z][a-z]{2} \d{1,2}$/);
});

test("an agent that is not a name (no run yet) is null", () => {
  assert.equal(parseThread({ ...row("a", "x"), agent: { kind: "unknown", reason: "no run" } }).agent, null);
});

test("the address names the chat and round-trips", () => {
  assert.equal(threadPath("t_abc"), "/chat/t_abc");
  assert.equal(threadIdOf("/chat/t_abc"), "t_abc");
  assert.equal(threadIdOf("/chat/t_abc/"), "t_abc");
  assert.equal(threadIdOf(threadPath("a b/c")), "a b/c");
  assert.equal(threadIdOf("/chat"), null);
  assert.equal(threadIdOf("/sign-in"), null);
});

test("New chat opens a fresh chat, and reuses the empty one it already made instead of piling up blanks", async () => {
  const { fetch, calls } = server([row("a", "Occupancy sensing")]);
  const list = new ThreadsController(clientOf(fetch));
  const first = await list.newChat(); // loads the list first, then creates
  assert.equal(first, "new-1");
  assert.equal(list.snapshot.threads[0].title, "New chat");
  assert.equal(await list.newChat(), first); // still empty: the same chat
  assert.equal(calls.filter((c) => c === "POST /threads").length, 1);
});

test("rename trims the name and keeps the row in place; an empty name does nothing", async () => {
  const { fetch, calls } = server([row("a", "Old"), row("b", "Other")]);
  const list = new ThreadsController(clientOf(fetch));
  await list.refresh();
  await list.rename("a", "  Occupancy sensing  ");
  assert.deepEqual(list.snapshot.threads.map((t) => t.title), ["Occupancy sensing", "Other"]);
  await list.rename("a", "   ");
  assert.equal(calls.filter((c) => c.startsWith("PATCH")).length, 1);
});

test("delete removes only that chat from the list", async () => {
  const { fetch } = server([row("a", "One"), row("b", "Two"), row("c", "Three")]);
  const list = new ThreadsController(clientOf(fetch));
  await list.refresh();
  await list.remove("b");
  assert.deepEqual(list.snapshot.threads.map((t) => t.id), ["a", "c"]);
});

test("an expired sign-in is flagged so the page goes to sign-in", async () => {
  const list = new ThreadsController(clientOf(async () => new Response("{}", { status: 401 })));
  await list.refresh();
  assert.equal(list.snapshot.unauthorized, true);
});

const turn = (runId: string, text: string, events: unknown[]): StoredTurn => ({ run_id: runId, user: { id: `u-${runId}`, text }, events, status: "done" });
const said = (id: string, text: string) => [
  { type: "TEXT_MESSAGE_START", messageId: id, role: "assistant" },
  { type: "TEXT_MESSAGE_CONTENT", messageId: id, delta: text },
  { type: "TEXT_MESSAGE_END", messageId: id },
];
const APPROVAL = { id: "i-ap", reason: "approval", message: "Approve send?", metadata: { run_id: "r2", approval_id: "a1", fingerprint: "fp", tool: "packets.request_send", recipient: "counsel@firm.example", packet_id: "pk1", packet_version: 2, args: { subject: "Packet" } } };

function past(): Record<string, ThreadMessages> {
  return {
    t1: {
      thread: row("t1", "Occupancy sensing"),
      turns: [
        turn("r1", "Research occupancy sensing", [...said("m1", "Here is what I found."), { type: "CUSTOM", name: "capabilities", value: { agents: [], note: "" } }]),
        turn("r2", "Review the patents", [...said("m2", "Pick one."), { type: "USER_MESSAGE", id: "u-typed", content: "INV-1 please" }, ...said("m3", "Ready to send.")]),
      ],
      pending: APPROVAL,
    },
    t2: { thread: row("t2", "Other chat"), turns: [turn("r9", "Hello", said("m9", "Hi there"))], pending: null },
  };
}

test("opening a past chat shows every turn, the typed answer, and the replies in order", async () => {
  const { fetch } = server([row("t1", "Occupancy sensing")], past());
  const chat = new ChatController(clientOf(fetch), () => "id");
  await chat.open("t1");
  const s = chat.snapshot;
  assert.equal(s.threadId, "t1");
  assert.deepEqual(s.messages.map((m) => [m.role, m.content]), [
    ["user", "Research occupancy sensing"], ["assistant", "Here is what I found."],
    ["user", "Review the patents"], ["assistant", "Pick one."], ["user", "INV-1 please"], ["assistant", "Ready to send."],
  ]);
  assert.deepEqual(s.turns.map((t) => t.runId), ["r1", "r2"]);
  assert.equal(exchanges(s).length, 3); // one per message the person sent
  assert.equal(s.running, false);
  assert.equal(s.runId, "r2");
});

test("an open approval comes back and can still be answered on the run that paused", async () => {
  const requests: { body: string }[] = [];
  const { fetch } = server([row("t1", "Occupancy sensing", "waiting")], past());
  const answering = async (url: string, init?: RequestInit) => {
    if (url.endsWith("/agui")) {
      requests.push({ body: String(init?.body) });
      const events = [{ type: "RUN_STARTED", threadId: "t1", runId: "r2" }, { type: "RUN_FINISHED", threadId: "t1", runId: "r2", outcome: { type: "success" } }];
      return new Response(events.map((e) => `data: ${JSON.stringify(e)}\n\n`).join(""), { status: 200, headers: { "Content-Type": "text/event-stream" } });
    }
    return fetch(url, init);
  };
  const chat = new ChatController(clientOf(answering), () => "id");
  await chat.open("t1");
  const card = chat.snapshot.pending;
  assert.equal(card?.type, "approval");
  assert.equal(chat.snapshot.runId, "r2");
  assert.equal(chat.snapshot.turns.length, 2); // reopening the card adds no empty turn
  if (card?.type !== "approval") return;
  await chat.approve(card);
  assert.equal(requests.length, 1);
  const sent = JSON.parse(requests[0].body) as { threadId: string; resume: { interruptId: string; payload: { decision: string } }[] };
  assert.equal(sent.threadId, "t1");
  assert.equal(sent.resume[0].interruptId, "i-ap");
  assert.equal(sent.resume[0].payload.decision, "approve");
  assert.equal(chat.snapshot.pending, null);
});

test("switching chats shows the other chat's own turns only", async () => {
  const { fetch } = server([row("t1", "One"), row("t2", "Two")], past());
  const client = clientOf(fetch);
  const first = new ChatController(client, () => "id");
  await first.open("t1");
  const second = new ChatController(client, () => "id"); // the page remounts on a new address
  await second.open("t2");
  assert.deepEqual(second.snapshot.messages.map((m) => m.content), ["Hello", "Hi there"]);
  assert.equal(second.snapshot.threadId, "t2");
  assert.equal(second.snapshot.pending, null);
  assert.equal(first.snapshot.threadId, "t1"); // the first is untouched
});

test("another person's chat id is a 404 the page can show as not found", async () => {
  const { fetch } = server([], {});
  const chat = new ChatController(clientOf(fetch), () => "id");
  await assert.rejects(chat.open("someone-elses"), (e) => e instanceof HttpError && e.status === 404);
});

test("an empty chat opens as the welcome state and its first message goes to that chat", async () => {
  const bodies: string[] = [];
  const base = server([row("t3", "New chat", "new")], { t3: { thread: row("t3", "New chat", "new"), turns: [], pending: null } });
  const f = async (url: string, init?: RequestInit) => {
    if (url.endsWith("/agui")) {
      bodies.push(String(init?.body));
      return new Response(`data: ${JSON.stringify({ type: "RUN_STARTED", threadId: "t3", runId: "r1" })}\n\n`, { status: 200 });
    }
    return base.fetch(url, init);
  };
  const chat = new ChatController(clientOf(f), () => "id");
  await chat.open("t3");
  assert.deepEqual(exchanges(chat.snapshot), []);
  await chat.send("hello");
  assert.equal((JSON.parse(bodies[0]) as { threadId: string }).threadId, "t3");
});

test("an item the page does not know is skipped, not drawn", async () => {
  const data: ThreadMessages = { thread: row("t4", "x"), turns: [turn("r1", "hi", [{ type: "SURPRISE" }, null, ...said("m1", "ok")])], pending: null };
  const { fetch } = server([], { t4: data });
  const chat = new ChatController(clientOf(fetch), () => "id");
  await chat.open("t4");
  assert.deepEqual(chat.snapshot.messages.map((m) => m.content), ["hi", "ok"]);
});

test("an empty chat is listed only while it is open", () => {
  const rows = [row("a", "New chat", "new", 0), row("b", "Research who already solves occupancy sensing"), row("c", "New chat", "new", 1)].map(parseThread);
  assert.deepEqual(listed(rows, "b").map((t) => t.id), ["b"]);
  assert.deepEqual(listed(rows, "c").map((t) => t.id), ["b", "c"]);
});
