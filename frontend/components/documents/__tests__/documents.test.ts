import assert from "node:assert/strict";
import { test } from "node:test";
import { reduce, initialState, type ChatState } from "../../../app/(chat)/lib/chatState";
import type { AgUiEvent } from "../../../app/(chat)/lib/contract";
import { documentText, linkMarkers, parseDocCard, sourceTarget, splitDocument, upsertDoc } from "../model";

const card = (over: Record<string, unknown> = {}) => ({
  artifact_id: "doc_1", version: 1, title: "Competitor landscape", description: "5 competitors", doc_kind: "competitor-landscape", subject: null,
  agent: "research", status: "current", filename: "competitor-landscape-v1.md", changed: true, ...over,
});

test("a document card is accepted whole or not at all", () => {
  const ok = parseDocCard(card());
  assert.equal(ok?.filename, "competitor-landscape-v1.md");
  assert.equal(ok?.version, 1);
  assert.equal(parseDocCard(card({ artifact_id: undefined })), null);
  assert.equal(parseDocCard(card({ version: "1" })), null);
  assert.equal(parseDocCard("nope"), null);
});

test("a new version replaces its card and a new document is added", () => {
  const a = parseDocCard(card())!;
  const b = parseDocCard(card({ artifact_id: "doc_2", title: "Memo" }))!;
  const v2 = parseDocCard(card({ version: 2, filename: "competitor-landscape-v2.md" }))!;
  const list = upsertDoc(upsertDoc([], a), b);
  assert.deepEqual(upsertDoc(list, v2).map((d) => [d.artifactId, d.version]), [["doc_1", 2], ["doc_2", 1]]);
});

test("document.ready events fill the turn of the run that sent them", () => {
  const events: AgUiEvent[] = [
    { type: "RUN_STARTED", threadId: "t", runId: "r1" },
    { type: "CUSTOM", name: "document.ready", value: card() },
    { type: "CUSTOM", name: "document.ready", value: card({ artifact_id: "doc_2", title: "Memo", filename: "m-v1.md" }) },
    { type: "CUSTOM", name: "document.ready", value: { broken: true } },
  ];
  const s: ChatState = events.reduce(reduce, initialState);
  assert.deepEqual(s.turns[0].documents.map((d) => d.title), ["Competitor landscape", "Memo"]);
});

const DOC = ["# Report", "", "Price is $4 [1] and $6 [2]. Not a source [9]. A link [x](https://a.example).", "", "## Sources", "", "1. NimbleRoom page, id src_a, URL https://n.example/p, date not recorded", "2. Review R-01, id R-01", "", "## Built from", "", "art_1@1", ""].join("\n");

test("a document splits into body, numbered sources and tail", () => {
  const d = splitDocument(DOC);
  assert.deepEqual(d.sources.map((s) => s.n), [1, 2]);
  assert.match(d.sources[0].text, /^NimbleRoom page/);
  assert.match(d.tail, /^## Built from/);
  assert.doesNotMatch(d.body, /Sources/);
  assert.deepEqual(splitDocument("# No sources").sources, []);
});

test("only markers that name a listed source become links", () => {
  const d = splitDocument(DOC);
  const linked = linkMarkers(d.body, new Set(d.sources.map((s) => s.n)));
  assert.match(linked, /\[\\\[1\\\]\]\(#source-1\)/);
  assert.match(linked, /\[\\\[2\\\]\]\(#source-2\)/);
  assert.match(linked, /Not a source \[9\]/); // no entry: stays as written
  assert.match(linked, /\[x\]\(https:\/\/a\.example\)/); // an ordinary link is not a marker
  assert.equal(sourceTarget("#source-2"), 2);
  assert.equal(sourceTarget("https://evil.example"), null);
});

test("the viewer reads the Markdown out of a saved document", () => {
  assert.equal(documentText(JSON.stringify({ header: { title: "T" }, markdown: "# T" })), "# T");
  assert.equal(documentText("not json"), null);
  assert.equal(documentText(JSON.stringify({ header: {} })), null);
});
