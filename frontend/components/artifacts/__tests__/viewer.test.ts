import assert from "node:assert/strict";
import { test } from "node:test";
import { AgUiClient } from "../../../app/(chat)/lib/client";
import { emptyTracker, outputs, reduceTracker, type TrackerEvent } from "../../tracker/model";
import { delta, saved, step } from "../../tracker/__tests__/fixtures";
import { outputChips } from "../../tracker/views";
import { staleNote, switchableVersions, targetOfCard, targetOfChip, targetOfInput, versionTarget, type ArtifactDetail } from "../open";
import { renderBody } from "../render";

const run = (events: TrackerEvent[]) => events.reduce(reduceTracker, emptyTracker);
const state = run([
  delta(step("s1", 2, "done", { outputs: [{ id: "p1", version: 1 }, { id: "p1", version: 2 }] })),
  saved("p1", 1, "counsel_packet", "Counsel packet · INV-1"), saved("p1", 2, "counsel_packet", "Counsel packet · INV-1"),
]);

test("a chip and a card both open the newest version; a made-from chip opens its exact version", () => {
  assert.deepEqual(targetOfChip(outputChips(state)[0]), { id: "p1", version: 2 });
  assert.deepEqual(targetOfCard(outputs(state)[0]), { id: "p1", version: 2 });
  assert.deepEqual(targetOfInput({ id: "f1", version: 1 }), { id: "f1", version: 1 });
});

const packet = JSON.stringify({ candidate: "INV-1", readiness: "needs_counsel", forms: [{ form: "disclosure_form:INV-1", ref: "f@1", fields: { title: "complete", contributors: "needs_counsel", figure_list: "missing" } }] });

test("a packet renders as a field list with complete, needs-counsel and missing statuses", () => {
  const body = renderBody("counsel_packet", packet);
  assert.equal(body.type, "sections");
  if (body.type !== "sections") return;
  assert.equal(body.banner, "Readiness: Needs counsel");
  assert.deepEqual(body.sections[0].fields.map((f) => [f.name, f.status]), [["Title", "complete"], ["Contributors", "needs_counsel"], ["Figure list", "missing"]]);
});

test("a company list renders as a table and a recommendation table lists its sources", () => {
  const t = renderBody("company-list", JSON.stringify({ companies: [{ name: "Veltrix", domains: ["v.example"], urls: ["a", "b"] }] }));
  assert.deepEqual(t, { type: "table", columns: ["Company", "Domains", "Pages"], rows: [["Veltrix", "v.example", "2"]] });
  const r = renderBody("recommendations", JSON.stringify({ recommendations: [{ candidate: "INV-1", action: "counsel_review", closest_family: "FAM-D", features_close: 0, features_total: 5, cites: ["notes/x@2"] }] }));
  assert.deepEqual(r.type === "table" && r.rows[0], ["INV-1", "Counsel review", "FAM-D", "0 of 5", "notes/x@2"]);
});

test("the experiment shows its thresholds as proposals", () => {
  const b = renderBody("experiment", JSON.stringify({ design: "Ask 10 managers.", thresholds: { proposed_min_responses: 10 }, label: "proposal" }));
  assert.equal(b.type === "sections" && /proposal/.test(b.banner ?? ""), true);
  assert.equal(b.type === "sections" && b.sections[1].fields[0].name, "Proposed min responses (proposed)");
});

test("an unknown kind or shape shows indented JSON, never the raw line", () => {
  const b = renderBody("voice-of-customer", '{"a":1,"b":[2]}');
  assert.equal(b.type === "json" && b.text, '{\n  "a": 1,\n  "b": [\n    2\n  ]\n}');
  assert.equal(renderBody("company-list", '{"other":1}').type, "json"); // a known kind with an unexpected shape
  assert.deepEqual(renderBody("form", "not json"), { type: "json", text: "not json" });
});

const detail = (over: Partial<ArtifactDetail> = {}): ArtifactDetail => ({
  artifact_id: "p1", version: 2, kind: "counsel_packet", name: "Counsel packet · INV-1", detail: "", status: "current", stale_reason: null,
  made_from: [{ id: "f1", version: 1, name: "Disclosure form · INV-1" }], field_counts: null, content: packet, versions: [1, 2], ...over,
});
test("the version switcher appears only with more than one version, and a click targets that version", () => {
  assert.deepEqual(switchableVersions(detail()), [1, 2]);
  assert.deepEqual(switchableVersions(detail({ versions: [1] })), []);
  assert.deepEqual(versionTarget(detail(), 1), { id: "p1", version: 1 });
});

test("a stale artifact shows its reason, and a current one shows no note", () => {
  assert.equal(staleNote(detail({ status: "stale", stale_reason: "closer prior art found" })), "Stale: closer prior art found");
  assert.equal(staleNote(detail({ status: "stale", stale_reason: null })), "Stale: Unknown reason");
  assert.equal(staleNote(detail()), null);
});

test("the client asks for an artifact version with the bearer token", async () => {
  const seen: { url: string; auth: string | undefined }[] = [];
  const client = new AgUiClient("http://api.test", async (u, init) => {
    seen.push({ url: u, auth: (init?.headers as Record<string, string>).Authorization });
    return Response.json(detail());
  }, () => "tok");
  assert.equal((await client.artifact("p1", 1)).artifact_id, "p1");
  await client.artifact("p 2", null);
  assert.deepEqual(seen, [{ url: "http://api.test/artifacts/p1?version=1", auth: "Bearer tok" }, { url: "http://api.test/artifacts/p%202", auth: "Bearer tok" }]);
});
