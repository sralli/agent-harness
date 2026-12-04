import assert from "node:assert/strict";
import { test } from "node:test";
import { AgUiClient } from "../../../app/(chat)/lib/client";
import { initialState, reduce } from "../../../app/(chat)/lib/chatState";
import { ChatController } from "../../../app/(chat)/lib/controller";
import type { AgUiEvent } from "../../../app/(chat)/lib/contract";
import { renderBody } from "../../artifacts/render";
import { allowedHref } from "../../chat/links";
import {
  KINDS_INFO, NO_EXCERPT, SHOWN_PER_KIND, groupFindings, isUnverified, parseCapabilities, parseReport, promptOf, sourceAction, sourceTip, sourceUrls, statItems, statsLine,
  type Finding, type ReportSource,
} from "../model";

const src = (over: Partial<ReportSource> = {}): ReportSource => ({ id: "src_1", label: "Veltrix page", excerpt: "Price: $5 per sensor per month.", url: "https://veltrix.example/product", date: "2026-05-01", artifact: "art_f@2", ...over });
const finding = (id: string, kind: Finding["kind"], sources: ReportSource[] = [src()]): Finding => ({ id, kind, text: `${id} text`, sources });

const REPORT = {
  title: "Research run report", agent: "research", overview: "Two vendors differ on price.",
  findings: [
    finding("F1", "conflict", [src({ id: "src_a", excerpt: "Price: $4" }), src({ id: "src_b", excerpt: "Price: $6" })]),
    finding("F2", "fact"), finding("F3", "vendor_claim"), finding("F4", "unknown", []),
  ],
  stats: { steps: 14, tool_calls: 151, distinct_tool_calls: 52, outputs: 8, unverified: 1 },
  follow_ups: [{ label: "Which price is current?", prompt: "Research which price is current" }],
  caveats: ["Vendor claims were not checked independently."],
};
const CAPS = {
  agents: [{ name: "research", title: "Research", purpose: "Finds competitors.", can: ["Check pages"], examples: ["Research occupancy sensing"] }],
  note: "Ask in plain words.",
};

test("a capabilities card needs every field; a plug-in agent's examples come through", () => {
  const card = parseCapabilities({ agents: [...CAPS.agents, { name: "scout", title: "Scout", purpose: "Looks.", can: [], examples: ["Scout the shelves"] }], note: "n" });
  assert.deepEqual(card?.agents.map((a) => a.examples), [["Research occupancy sensing"], ["Scout the shelves"]]);
  assert.equal(parseCapabilities({ agents: [{ name: "x" }], note: "n" }), null);
  assert.equal(parseCapabilities(null), null);
});

test("a report is accepted whole or not at all", () => {
  assert.equal(parseReport(REPORT)?.findings.length, 4);
  assert.equal(parseReport({ ...REPORT, findings: [{ ...REPORT.findings[0], kind: "opinion" }] }), null);
  assert.equal(parseReport({ ...REPORT, stats: { steps: "many" } }), null);
  assert.equal(parseReport({ ...REPORT, follow_ups: [{ label: "x" }] }), null);
});

test("findings group by kind in a fixed order and each badge explains its kind", () => {
  const groups = groupFindings(REPORT.findings as Finding[]);
  assert.deepEqual(groups.map((g) => g.kind), ["conflict", "fact", "vendor_claim", "unknown"]);
  assert.equal(groups.find((g) => g.kind === "vendor_claim")?.info.tip, "Vendor claim: stated by the vendor on its own page; nobody has checked it independently.");
  for (const k of Object.values(KINDS_INFO)) assert.ok(k.tip.startsWith(k.label));
});

test("a long group shows the first few and the rest on request", () => {
  const many = Array.from({ length: SHOWN_PER_KIND + 3 }, (_, i) => finding(`F${i}`, "fact"));
  const [g] = groupFindings(many);
  assert.equal(g.shown.length, SHOWN_PER_KIND);
  assert.equal(g.hidden, 3);
  assert.equal(groupFindings(many, new Set(["fact"]))[0].hidden, 0);
});

test("a source tooltip shows the excerpt, id, date and URL; one with no excerpt says so", () => {
  const tip = sourceTip(src());
  assert.equal(tip.excerpt, "Price: $5 per sensor per month.");
  assert.deepEqual(tip.lines, ["Date 2026-05-01", "https://veltrix.example/product"]);
  const bare = sourceTip(src({ excerpt: null, url: null, date: null }));
  assert.equal(bare.excerpt, NO_EXCERPT);
  assert.equal(bare.hasExcerpt, false);
  assert.deepEqual(bare.lines, []);
});

test("a finding with no excerpt, or an unknown, is shown as unverified", () => {
  assert.equal(isUnverified(finding("F1", "fact", [src({ excerpt: null })])), true);
  assert.equal(isUnverified(finding("F2", "fact", [])), true);
  assert.equal(isUnverified(finding("F3", "unknown")), true);
  assert.equal(isUnverified(finding("F4", "fact")), false);
});

test("a source click opens its saved artifact, or the Why panel when it has none", () => {
  assert.deepEqual(sourceAction(src()), { kind: "artifact", id: "art_f", version: 2 });
  assert.deepEqual(sourceAction(src({ artifact: null })), { kind: "why", ids: ["src_1"] });
  assert.deepEqual(sourceAction(src({ artifact: "no-version" })), { kind: "why", ids: ["src_1"] });
});

test("the stats row reads the four counts", () => {
  assert.deepEqual(statItems(parseReport(REPORT)!.stats).map((s) => [s.label, s.value]), [["Steps", 14], ["Tool calls", 151], ["Outputs", 8], ["Unverified", 1]]);
});

test("the stats line says how many calls were distinct", () => {
  const report = parseReport(REPORT);
  assert.ok(report);
  assert.equal(statsLine(report.stats), "14 steps · 151 tool calls, 52 distinct · 8 outputs · 1 unverified");
  assert.equal(statsLine({ ...report.stats, distinct_tool_calls: null }), "14 steps · 151 tool calls · 8 outputs · 1 unverified");
});

test("the stats line counts the steps whose code the model wrote, and the fallbacks", () => {
  const report = parseReport({ ...REPORT, stats: { ...REPORT.stats, code_steps: 13, model_code_steps: 12, fallback_steps: 1 } });
  assert.ok(report);
  assert.ok(statsLine(report.stats).endsWith(" · 12 of 13 steps ran model-written code; 1 fallback"));
  assert.ok(statsLine({ ...report.stats, model_code_steps: 0, fallback_steps: 0 }).endsWith("1 unverified"));
  const mixed = parseReport({ ...REPORT, stats: { ...REPORT.stats, code_steps: 13, model_code_steps: 10, asking_steps: 2, limit_steps: 1 } });
  assert.ok(mixed);
  assert.ok(statsLine(mixed.stats).endsWith(" · 10 of 13 steps ran model-written code; 2 stopped to ask a question; 1 stopped at a limit"));
});

test("a link in model text is kept only when a stored source names it", () => {
  const urls = new Set(["https://vendor.example/pricing"]);
  assert.equal(allowedHref("https://vendor.example/pricing", urls), "https://vendor.example/pricing");
  assert.equal(allowedHref("https://evil.example/", urls), null);
  assert.equal(allowedHref("javascript:alert(1)", new Set(["javascript:alert(1)"])), null);
  assert.equal(allowedHref("data:text/html,x", urls), null);
  assert.equal(allowedHref(undefined, urls), null);
  const report = parseReport(REPORT);
  assert.ok(report);
  assert.ok(sourceUrls(report) instanceof Set);
});

test("the report and the capabilities card belong to the turn that sent them", () => {
  let s = reduce(initialState, { type: "RUN_STARTED", threadId: "t", runId: "r1" });
  s = reduce(s, { type: "CUSTOM", name: "report.ready", value: REPORT });
  s = reduce(s, { type: "CUSTOM", name: "capabilities", value: CAPS });
  assert.equal(s.turns[0].report?.title, "Research run report");
  assert.equal(s.turns[0].capabilities?.agents[0].name, "research");
  s = reduce(s, { type: "CUSTOM", name: "report.ready", value: { nonsense: true } }); // an unreadable report is dropped, not guessed
  assert.equal(s.turns[0].report, null);
});

function stub(replies: string[]) {
  const bodies: { messages: { role: string; content: string }[] }[] = [];
  const fetch = async (url: string, init?: RequestInit): Promise<Response> => {
    if (url.endsWith("/agents")) return Response.json(CAPS);
    bodies.push(JSON.parse(String(init?.body)));
    const events: AgUiEvent[] = [{ type: "RUN_STARTED", threadId: "t", runId: `r${bodies.length}` }, { type: "TEXT_MESSAGE_START", messageId: `m${bodies.length}`, role: "assistant" }, { type: "TEXT_MESSAGE_CONTENT", messageId: `m${bodies.length}`, delta: replies[bodies.length - 1] ?? "ok" }, { type: "TEXT_MESSAGE_END", messageId: `m${bodies.length}` }, { type: "RUN_FINISHED", threadId: "t", runId: `r${bodies.length}` }];
    return new Response(events.map((e) => `data: ${JSON.stringify(e)}\n\n`).join(""), { headers: { "Content-Type": "text/event-stream" } });
  };
  return { bodies, fetch };
}

test("the empty chat welcome is fetched from /agents and parsed", async () => {
  const { fetch } = stub([]);
  const card = await new AgUiClient("http://api.test", fetch, () => "tok").agents();
  assert.equal(card?.agents[0].examples[0], "Research occupancy sensing");
});

test("clicking a follow-up or an example chip sends its prompt as the next message", async () => {
  const { bodies, fetch } = stub(["done", "done"]);
  let n = 0;
  const controller = new ChatController(new AgUiClient("http://api.test", fetch, () => "tok"), () => `id${++n}`);
  await controller.send(promptOf(REPORT.follow_ups[0]));
  await controller.send(promptOf(CAPS.agents[0].examples[0]));
  assert.deepEqual(bodies.map((b) => b.messages.at(-1)?.content), ["Research which price is current", "Research occupancy sensing"]);
  assert.equal(bodies[0].messages.at(-1)?.role, "user");
});

test("the artifact viewer reads a saved run report as sections", () => {
  const body = renderBody("run-report", JSON.stringify(REPORT));
  assert.equal(body.type, "sections");
  if (body.type !== "sections") return;
  assert.deepEqual(body.sections.map((s) => s.title), ["Overview", "Conflicts", "Facts", "Vendor claims", "Unknown", "Follow-ups"]);
  assert.match(body.banner ?? "", /not checked independently/);
  assert.match(body.sections[1].fields[0].value ?? "", /Price: \$4/);
  assert.match(body.sections[4].fields[0].value ?? "", /F4 text/);
});
