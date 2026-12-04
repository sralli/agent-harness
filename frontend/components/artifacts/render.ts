// What an artifact's saved content looks like to a person: a table, a field list, labelled sections, or pretty JSON.
// Pure functions over the stored JSON text; a shape this file does not know falls back to indented JSON.

export type FieldStatus = "complete" | "missing" | "needs_counsel";
export interface FieldRow { name: string; value: string | null; status: FieldStatus | null }
export interface Section { title: string; fields: FieldRow[]; note?: string | null }
export type ArtifactBody =
  | { type: "table"; columns: string[]; rows: string[][] }
  | { type: "sections"; banner: string | null; sections: Section[] }
  | { type: "json"; text: string };

type Obj = Record<string, unknown>;
const isObj = (v: unknown): v is Obj => typeof v === "object" && v !== null && !Array.isArray(v);
const arr = (v: unknown): unknown[] => (Array.isArray(v) ? v : []);
const STATUSES = new Set(["complete", "missing", "needs_counsel"]);

/** "interval_step_rule" reads "Interval step rule". */
export const humanKey = (k: string): string => { const t = k.replace(/[_-]+/g, " ").trim(); return t.charAt(0).toUpperCase() + t.slice(1); };

/** One value on a line or two: text as is, lists joined, objects as `key: value` pairs. A missing value stays "Unknown". */
export function show(v: unknown): string {
  if (v === null || v === undefined || v === "") return "Unknown";
  if (typeof v === "string") return v;
  if (typeof v === "number" || typeof v === "boolean") return String(v);
  if (Array.isArray(v)) return v.map(show).join("; ");
  const o = v as Obj;
  if (typeof o.state === "string" && "value" in o) return o.state === "known" ? show(o.value) : "Unknown";
  if (typeof o.kind === "string" && "value" in o) return o.kind === "known" ? show(o.value) : "Unknown";
  if (typeof o.kind === "string" && typeof o.reason === "string") return `Unknown: ${o.reason}`;
  return Object.entries(o).map(([k, x]) => `${humanKey(k)}: ${show(x)}`).join("; ");
}

export function prettyJson(content: string): string {
  try { return JSON.stringify(JSON.parse(content), null, 2); } catch { return content; }
}
const fallback = (content: string): ArtifactBody => ({ type: "json", text: prettyJson(content) });

function statusFields(fields: Obj): FieldRow[] {
  return Object.entries(fields).map(([name, s]) => ({ name: humanKey(name), value: null, status: typeof s === "string" && STATUSES.has(s) ? (s as FieldStatus) : null }));
}

function table(columns: string[], rows: string[][]): ArtifactBody { return { type: "table", columns, rows }; }

function companies(d: Obj): ArtifactBody | null {
  const list = arr(d.companies);
  return list.length === 0 ? null : table(["Company", "Domains", "Pages"], list.map((c) => { const o = isObj(c) ? c : {}; return [show(o.name), show(o.domains), show(arr(o.urls).length)]; }));
}

function competitorMatrix(d: Obj): ArtifactBody | null {
  const cols = arr(d.columns).filter((c): c is string => typeof c === "string");
  const rows = arr(d.rows);
  if (cols.length === 0 || rows.length === 0) return null;
  return table(["Company", ...cols.map(humanKey)], rows.map((r) => { const o = isObj(r) ? r : {}; return [show(o.company), ...cols.map((c) => show(o[c]))]; }));
}

function recommendations(d: Obj): ArtifactBody | null {
  const list = arr(d.recommendations);
  if (list.length === 0) return null;
  return table(["Candidate", "Next action", "Closest prior art", "Features close", "Sources"], list.map((r) => {
    const o = isObj(r) ? r : {};
    return [show(o.candidate), humanKey(show(o.action)), show(o.closest_family), `${show(o.features_close)} of ${show(o.features_total)}`, show(o.cites)];
  }));
}

function claimChart(d: Obj): ArtifactBody | null {
  const rows = arr(d.rows).filter(isObj);
  if (rows.length === 0) return null;
  const families = [...new Set(rows.flatMap((r) => Object.keys(isObj(r.cells) ? r.cells : {})))];
  return table(["Feature", ...families], rows.map((r) => {
    const cells = isObj(r.cells) ? r.cells : {};
    return [show(r.feature), ...families.map((f) => { const c = isObj(cells[f]) ? cells[f] : {}; return `${humanKey(show(c.state))}, overlap ${show(c.overlap)}`; })];
  }));
}

function form(d: Obj): ArtifactBody | null {
  if (!isObj(d.fields)) return null;
  return { type: "sections", banner: null, sections: [{ title: humanKey(show(d.form).split(":")[0]), fields: Object.entries(d.fields).map(([name, v]) => ({ name: humanKey(name), value: show(v), status: null })) }] };
}

function packet(d: Obj): ArtifactBody | null {
  const forms = arr(d.forms).filter(isObj);
  if (forms.length === 0) return null;
  return { type: "sections", banner: d.readiness === undefined ? null : `Readiness: ${humanKey(show(d.readiness))}`,
    sections: forms.map((f) => ({ title: humanKey(show(f.form).split(":")[0]), fields: statusFields(isObj(f.fields) ? f.fields : {}) })) };
}

function fieldValidation(d: Obj): ArtifactBody | null {
  const subjects = Object.entries(d).filter(([, v]) => isObj(v) && isObj(v.fields));
  if (subjects.length === 0) return null;
  return { type: "sections", banner: null, sections: subjects.map(([id, v]) => { const o = v as Obj; return { title: id, note: o.readiness === undefined ? null : `Readiness: ${humanKey(show(o.readiness))}`, fields: statusFields(o.fields as Obj) }; }) };
}

function experiment(d: Obj): ArtifactBody | null {
  if (typeof d.design !== "string") return null;
  const thresholds = isObj(d.thresholds) ? Object.entries(d.thresholds).map(([k, v]): FieldRow => ({ name: `${humanKey(k)} (proposed)`, value: show(v), status: null })) : [];
  return { type: "sections", banner: "A proposal. These thresholds are suggestions to test; nothing here is measured.",
    sections: [{ title: "Design", fields: [{ name: "Test", value: d.design, status: null }] }, ...(thresholds.length > 0 ? [{ title: "Thresholds", fields: thresholds }] : [])] };
}

function invention(d: Obj): ArtifactBody | null {
  if (typeof d.invention_id !== "string") return null;
  const fields = Object.entries(d).map(([k, v]): FieldRow => ({ name: humanKey(k), value: show(v), status: null }));
  return { type: "sections", banner: null, sections: fields.map((f) => ({ title: f.name, fields: [{ name: f.name, value: f.value, status: null }] })) };
}

function gapQuestions(d: Obj): ArtifactBody | null {
  const list = arr(d.questions).filter(isObj);
  return list.length === 0 ? null : table(["Candidate", "Question", "Ask", "Answer"], list.map((q) => [show(q.candidate), show(q.question), show(q.ask_of), show(q.answer)]));
}

function selection(d: Obj): ArtifactBody | null {
  return Array.isArray(d.selected) ? { type: "sections", banner: null, sections: [{ title: "Selected", fields: d.selected.map((s): FieldRow => ({ name: show(s), value: null, status: null })) }] } : null;
}

const KIND_TITLES: Record<string, string> = { conflict: "Conflicts", fact: "Facts", vendor_claim: "Vendor claims", inference: "Inferences", unknown: "Unknown" };

function runReport(d: Obj): ArtifactBody | null {
  const findings = arr(d.findings).filter(isObj);
  if (typeof d.overview !== "string") return null;
  const sections: Section[] = [{ title: "Overview", fields: [{ name: "Summary", value: d.overview, status: null }] }];
  for (const [kind, title] of Object.entries(KIND_TITLES)) {
    const of = findings.filter((f) => f.kind === kind);
    if (of.length === 0) continue;
    sections.push({ title, fields: of.map((f): FieldRow => ({ name: show(f.id), value: `${show(f.text)}${arr(f.sources).filter(isObj).map((s) => `\n- ${show(s.label)} (${show(s.id)}): ${s.excerpt ? show(s.excerpt) : "no excerpt recorded"}`).join("")}`, status: null })) });
  }
  const follow = arr(d.follow_ups).filter(isObj).map((f): FieldRow => ({ name: show(f.label), value: show(f.prompt), status: null }));
  if (follow.length > 0) sections.push({ title: "Follow-ups", fields: follow });
  const caveats = arr(d.caveats).map((c) => show(c));
  return { type: "sections", banner: caveats.length > 0 ? caveats.join(" ") : null, sections };
}

const BY_KIND: Record<string, (d: Obj) => ArtifactBody | null> = {
  "company-list": companies, "competitor-matrix": competitorMatrix, recommendations, "feature-matrix": claimChart, form, counsel_packet: packet,
  "field-validation": fieldValidation, "run-report": runReport, experiment, "gap-questions": gapQuestions, selection,
};

/** The readable body for one artifact version. `content` is the stored text. */
export function renderBody(kind: string, content: string): ArtifactBody {
  let data: unknown;
  try { data = JSON.parse(content); } catch { return { type: "json", text: content }; }
  if (!isObj(data)) return fallback(content);
  const make = kind.startsWith("invention-record") ? invention : BY_KIND[kind];
  return (make ? make(data) : null) ?? fallback(content);
}
