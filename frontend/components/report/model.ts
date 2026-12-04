// View-models for the welcome card and the run report. The .tsx files only draw what is here.
// A report is accepted whole or not at all; nothing is guessed or filled in.

export interface AgentCapability { name: string; title: string; purpose: string; can: string[]; examples: string[] }
export interface Capabilities { agents: AgentCapability[]; note: string }

export type FindingKind = "fact" | "vendor_claim" | "inference" | "unknown" | "conflict";
export interface ReportSource { id: string; label: string; excerpt: string | null; url: string | null; date: string | null; artifact: string | null }
export interface Finding { id: string; text: string; kind: FindingKind; sources: ReportSource[] }
export interface ReportStats { steps: number; tool_calls: number; distinct_tool_calls: number | null; outputs: number; unverified: number; code_steps: number; model_code_steps: number; asking_steps: number; limit_steps: number; fallback_steps: number }
export interface FollowUp { label: string; prompt: string }
export interface Citation { n: number; finding_id: string }
export interface Report { title: string; agent: string; overview: string; findings: Finding[]; stats: ReportStats; follow_ups: FollowUp[]; caveats: string[]; citations: Citation[] }

type Obj = Record<string, unknown>;
const isObj = (v: unknown): v is Obj => typeof v === "object" && v !== null && !Array.isArray(v);
const strings = (v: unknown): string[] | null => (Array.isArray(v) && v.every((x) => typeof x === "string") ? (v as string[]) : null);
const count = (v: unknown): number => (typeof v === "number" ? v : 0);
const text = (v: unknown): string | null => (typeof v === "string" ? v : null);
const orNull = (v: unknown): string | null => (typeof v === "string" && v !== "" ? v : null);

export function parseCapabilities(v: unknown): Capabilities | null {
  if (!isObj(v) || !Array.isArray(v.agents) || typeof v.note !== "string") return null;
  const agents: AgentCapability[] = [];
  for (const a of v.agents) {
    if (!isObj(a)) return null;
    const can = strings(a.can);
    const examples = strings(a.examples);
    const [name, title, purpose] = [text(a.name), text(a.title), text(a.purpose)];
    if (name === null || title === null || purpose === null || can === null || examples === null) return null;
    agents.push({ name, title, purpose, can, examples });
  }
  return { agents, note: v.note };
}

const KINDS = new Set<string>(["fact", "vendor_claim", "inference", "unknown", "conflict"]);

function parseSource(v: unknown): ReportSource | null {
  if (!isObj(v)) return null;
  const [id, label] = [text(v.id), text(v.label)];
  if (id === null || label === null) return null;
  return { id, label, excerpt: orNull(v.excerpt), url: orNull(v.url), date: orNull(v.date), artifact: orNull(v.artifact) };
}

function parseFinding(v: unknown): Finding | null {
  if (!isObj(v) || !Array.isArray(v.sources) || typeof v.kind !== "string" || !KINDS.has(v.kind)) return null;
  const [id, body] = [text(v.id), text(v.text)];
  const sources = v.sources.map(parseSource);
  if (id === null || body === null || sources.some((s) => s === null)) return null;
  return { id, text: body, kind: v.kind as FindingKind, sources: sources as ReportSource[] };
}

export function parseReport(v: unknown): Report | null {
  if (!isObj(v) || !Array.isArray(v.findings) || !Array.isArray(v.follow_ups) || !isObj(v.stats)) return null;
  const [title, agent, overview, caveats] = [text(v.title), text(v.agent), text(v.overview), strings(v.caveats)];
  const findings = v.findings.map(parseFinding);
  const s = v.stats;
  const nums = [s.steps, s.tool_calls, s.outputs, s.unverified];
  const followUps = v.follow_ups.map((f) => (isObj(f) && text(f.label) !== null && text(f.prompt) !== null ? { label: f.label as string, prompt: f.prompt as string } : null));
  const cites = (Array.isArray(v.citations) ? v.citations : []).map((c) => (isObj(c) && typeof c.n === "number" && typeof c.finding_id === "string" ? { n: c.n, finding_id: c.finding_id } : null));
  if (title === null || agent === null || overview === null || caveats === null || cites.some((c) => c === null)) return null;
  if (findings.some((f) => f === null) || followUps.some((f) => f === null) || !nums.every((n) => typeof n === "number")) return null;
  return {
    title, agent, overview, caveats, findings: findings as Finding[], follow_ups: followUps as FollowUp[], citations: cites as Citation[],
    stats: { steps: nums[0] as number, tool_calls: nums[1] as number, distinct_tool_calls: typeof s.distinct_tool_calls === "number" ? s.distinct_tool_calls : null, outputs: nums[2] as number, unverified: nums[3] as number, code_steps: count(s.code_steps), model_code_steps: count(s.model_code_steps), asking_steps: count(s.asking_steps), limit_steps: count(s.limit_steps), fallback_steps: count(s.fallback_steps) },
  };
}

// ---- what the card shows ------------------------------------------------------------------

export interface KindInfo { label: string; tip: string }
/** The order findings are grouped in, and what each kind's badge says when asked. */
export const KIND_ORDER: FindingKind[] = ["conflict", "fact", "vendor_claim", "inference", "unknown"];
export const KINDS_INFO: Record<FindingKind, KindInfo> = {
  conflict: { label: "Conflict", tip: "Conflict: two sources disagree. Both values are shown, and neither is picked for you." },
  fact: { label: "Fact", tip: "Fact: read from a source the tools returned, with the excerpt it came from." },
  vendor_claim: { label: "Vendor claim", tip: "Vendor claim: stated by the vendor on its own page; nobody has checked it independently." },
  inference: { label: "Inference", tip: "Inference: drawn from the evidence; no source states it outright. Treat it as a lead to check." },
  unknown: { label: "Unknown", tip: "Unknown: the evidence does not say, or a source could not be checked. Nothing is filled in." },
};

export const NO_EXCERPT = "No excerpt was recorded for this source.";
export const UNVERIFIED_LABEL = "Unverified: no excerpt";
export const SHOWN_PER_KIND = 4;

export interface FindingGroup { kind: FindingKind; info: KindInfo; shown: Finding[]; hidden: number }

/** Findings grouped by kind in a fixed order. Each group shows the first few until `all` is set. */
export function groupFindings(findings: Finding[], all: ReadonlySet<FindingKind> = new Set()): FindingGroup[] {
  return KIND_ORDER.flatMap((kind) => {
    const of = findings.filter((f) => f.kind === kind);
    if (of.length === 0) return [];
    const shown = all.has(kind) ? of : of.slice(0, SHOWN_PER_KIND);
    return [{ kind, info: KINDS_INFO[kind], shown, hidden: of.length - shown.length }];
  });
}

/** A finding with nothing to show for it says so; an unknown with an excerpt keeps the excerpt. */
export const isUnverified = (f: Finding): boolean => f.kind === "unknown" || !f.sources.some((s) => s.excerpt !== null);

export interface StatItem { key: keyof ReportStats; label: string; value: number }
export function statItems(s: ReportStats): StatItem[] {
  return [
    { key: "steps", label: "Steps", value: s.steps },
    { key: "tool_calls", label: "Tool calls", value: s.tool_calls },
    { key: "outputs", label: "Outputs", value: s.outputs },
    { key: "unverified", label: "Unverified", value: s.unverified },
  ];
}

/** "4 steps, 151 tool calls, 52 distinct, 3 outputs, 0 unverified"; the distinct count shows only when the two differ. */
export function statsLine(s: ReportStats): string {
  const items = statItems(s).map((i) => {
    const word = i.label.toLowerCase();
    return i.key === "tool_calls" && s.distinct_tool_calls !== null && s.distinct_tool_calls < s.tool_calls ? `${i.value} ${word}, ${s.distinct_tool_calls} distinct` : `${i.value} ${word}`;
  });
  const code = codeLine(s);
  return (code === null ? items : [...items, code]).join(" · ");
}

/** "12 of 13 steps ran model-written code; 1 fallback"; null when no step ran skill code with a model writer. */
export function codeLine(s: ReportStats): string | null {
  if (s.model_code_steps + s.asking_steps + s.limit_steps + s.fallback_steps === 0) return null;
  const fallback = s.fallback_steps === 0 ? "" : `; ${s.fallback_steps} ${s.fallback_steps === 1 ? "fallback" : "fallbacks"}`;
  const asking = s.asking_steps === 0 ? "" : `; ${s.asking_steps} stopped to ask a question`;
  const limit = s.limit_steps === 0 ? "" : `; ${s.limit_steps} stopped at a limit`;
  return `${s.model_code_steps} of ${s.code_steps} steps ran model-written code${asking}${limit}${fallback}`;
}

/** The URLs the report's own sources name: the only addresses an answer may link to. */
export function sourceUrls(report: Report): Set<string> {
  return new Set(report.findings.flatMap((f) => f.sources.flatMap((s) => (s.url === null ? [] : [s.url]))));
}

export interface SourceTip { title: string; lines: string[]; excerpt: string; hasExcerpt: boolean }
/** What a source chip's tooltip shows: the excerpt (or that there is none), the date and the URL when known. Ids stay in the viewer. */
export function sourceTip(s: ReportSource): SourceTip {
  const lines: string[] = [];
  if (s.date !== null) lines.push(`Date ${s.date}`);
  if (s.url !== null) lines.push(s.url);
  return { title: s.label, lines, excerpt: s.excerpt ?? NO_EXCERPT, hasExcerpt: s.excerpt !== null };
}

export type SourceAction = { kind: "artifact"; id: string; version: number } | { kind: "why"; ids: string[] };
/** A click opens the saved artifact the excerpt came from; a source with none opens the Why panel on its id. */
export function sourceAction(s: ReportSource): SourceAction {
  const at = s.artifact === null ? -1 : s.artifact.lastIndexOf("@");
  const version = at >= 0 && s.artifact !== null && /^\d+$/.test(s.artifact.slice(at + 1)) ? Number(s.artifact.slice(at + 1)) : null;
  if (s.artifact === null || version === null) return { kind: "why", ids: [s.id] };
  return { kind: "artifact", id: s.artifact.slice(0, at), version };
}

/** A follow-up or an example chip sends this text as the next message. */
export const promptOf = (c: FollowUp | string): string => (typeof c === "string" ? c : c.prompt);

export interface CitedFinding { n: number; finding: Finding; source: ReportSource | null; shown: ReportSource[] }

/** What each [n] in the answer stands for: its finding and the first source that has an excerpt (else the first source); a conflict lists all its sources. Only numbers the report lists resolve. */
export function citedFindings(report: Report): Map<number, CitedFinding> {
  const out = new Map<number, CitedFinding>();
  for (const c of report.citations) {
    const finding = report.findings.find((f) => f.id === c.finding_id);
    if (finding === undefined) continue;
    const source = finding.sources.find((s) => s.excerpt !== null) ?? finding.sources[0] ?? null;
    // a conflict shows every side with its excerpt; any other finding shows the one source a click opens
    out.set(c.n, { n: c.n, finding, source, shown: finding.kind === "conflict" ? finding.sources : source === null ? [] : [source] });
  }
  return out;
}

/** Split answer text into plain runs and [n] markers; a marker with no entry in `known` stays plain text. */
export function splitCitations(text: string, known: ReadonlySet<number>): ({ text: string } | { cite: number })[] {
  const out: ({ text: string } | { cite: number })[] = [];
  let last = 0;
  for (const m of text.matchAll(/\[(\d{1,2})\]/g)) {
    const n = Number(m[1]);
    if (!known.has(n)) continue;
    if (m.index > last) out.push({ text: text.slice(last, m.index) });
    out.push({ cite: n });
    last = m.index + m[0].length;
  }
  if (last < text.length) out.push({ text: text.slice(last) });
  return out;
}

/** How many follow-up rows sit under the newest answer. */
export const FOLLOW_UPS_SHOWN = 3;
