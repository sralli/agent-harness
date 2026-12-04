// Plain words for the trace: what the run did, in sentences a person reads, never tool names.
import { answeredAsks, askKey, stepList, type CallView, type SavedInfo, type StepView, type TrackerState } from "../tracker/model";
import { formatWorked, type StepRow } from "../tracker/views";

// tool -> past-tense verb, singular noun, plural noun, and what a failed call says
const TOOLS: Record<string, [string, string, string, string]> = {
  "products.search": ["searched", "product", "products", "A product search failed"],
  "pages.fetch": ["fetched", "page", "pages", "A page could not be fetched"],
  "reviews.query": ["read", "review set", "review sets", "A review lookup failed"],
  "keywords.query": ["looked up", "keyword", "keywords", "A keyword lookup failed"],
  "companies.resolve": ["merged", "company lookup", "company lookups", "A company match failed"],
  "evidence.excerpt": ["saved", "excerpt", "excerpts", "An excerpt could not be saved"],
  "patents.search": ["searched", "patent list", "patent lists", "A patent search failed"],
  "patents.fetch": ["read", "patent", "patents", "A patent could not be read"],
  "patents.family": ["checked", "patent family", "patent families", "A family check failed"],
  "docs.list": ["listed", "document set", "document sets", "A document list failed"],
  "docs.read": ["read", "document", "documents", "A document could not be read"],
  "artifacts.save": ["saved", "output", "outputs", "An output could not be saved"],
  "artifacts.get": ["opened", "output", "outputs", "An output could not be opened"],
  "forms.fill": ["filled", "form", "forms", "A form could not be filled"],
  "forms.validate": ["checked", "form", "forms", "A form check failed"],
  "packets.build": ["built", "packet", "packets", "A packet could not be built"],
  "packets.request_send": ["requested", "send", "sends", "A send request failed"],
};

const humanTool = (tool: string): string => tool.replace(/[._]+/g, " ");
const cap = (s: string): string => s.slice(0, 1).toUpperCase() + s.slice(1);

/** "searched 8 products": one phrase for the calls of one tool. */
export function toolPhrase(tool: string, count: number): string {
  const w = TOOLS[tool];
  return w === undefined ? `used ${humanTool(tool)} ${count} ${count === 1 ? "time" : "times"}` : `${w[0]} ${count} ${count === 1 ? w[1] : w[2]}`;
}

/** What one problem call says, in words: "A page could not be fetched (limit reached)". */
export function problemText(call: CallView): string {
  const base = TOOLS[call.tool]?.[3] ?? `${cap(humanTool(call.tool))} failed`;
  if (call.outcome === "denied") return cap(deniedReason(call));
  return call.outcome === "limit" ? `${base} (limit reached)` : base;
}

/** Why a call was denied, in words: "research cannot call packets.request_send". */
export function deniedReason(call: CallView): string {
  const m = /agent (\S+) may not use (\S+)/.exec(call.reason ?? "");
  if (m !== null) return `${m[1]} cannot call ${m[2]}`;
  return (call.reason ?? "").replace(/^permission denied: /, "") || `${call.tool} was not allowed`;
}

/** The calls of a list that no earlier call repeated. The tool door answers a repeated read from the run's log, so a later step normally adds no row; the trace still counts a repeated ask once, and two asks are the same only when the tool and the whole arguments match. */
export function newCalls(calls: CallView[], seen: Set<string> = new Set()): CallView[] {
  return calls.filter((c) => {
    const k = askKey(c);
    if (seen.has(k)) return false;
    seen.add(k);
    return true;
  });
}

/** Each step's own new calls, in step order. */
export function freshByStep(rows: StepRow[]): Map<string, CallView[]> {
  const seen = new Set<string>();
  return new Map(rows.map((r) => [r.id, newCalls(r.calls, seen)]));
}

/** The count in a saved output's detail line, such as 5 in "5 companies". */
const countIn = (saved: Record<string, SavedInfo>, kind: string): number | null => {
  for (const info of Object.values(saved)) {
    const m = info.kind === kind ? /^(\d+)\b/.exec(info.detail ?? "") : null;
    if (m !== null) return Number(m[1]);
  }
  return null;
};

/** What the company merge did, worded from the saved results: "merged 10 leads into 5 companies". Each call lists the leads again, so the number of calls says nothing about companies. */
export function mergePhrase(saved: Record<string, SavedInfo>): string {
  const leads = countIn(saved, "competitor-leads");
  const companies = countIn(saved, "company-list");
  const from = leads === null ? "leads" : `${leads} ${leads === 1 ? "lead" : "leads"}`;
  const into = companies === null ? "companies" : `${companies} ${companies === 1 ? "company" : "companies"}`;
  return `merged ${from} into ${into}`;
}

/** "searched 8 products": the tool phrases of a list of calls, in the order tools first appear. `saved` words the company merge from its stored result. */
export function phrases(calls: CallView[], saved: Record<string, SavedInfo> = {}): string[] {
  const counts = new Map<string, number>();
  for (const c of calls) counts.set(c.tool, (counts.get(c.tool) ?? 0) + 1);
  return [...counts]
    .filter(([tool]) => tool !== "artifacts.save")
    .map(([tool, n]) => (tool === "companies.resolve" ? mergePhrase(saved) : toolPhrase(tool, n)));
}

/** The finished trace in one line: "Searched 8 products, fetched 6 pages · 1 failed". Without calls it says how long the run took. */
export function pastSummary(s: TrackerState): string {
  const fresh = newCalls(s.calls);
  const said = phrases(fresh, s.saved).slice(0, 3);
  const answered = answeredAsks(s.calls);
  const failed = fresh.filter((c) => c.outcome === "failed" && !answered.has(askKey(c))).length; // a failed call that a retry answered is recovered; a denied or limited call is not a failure
  const denied = [...new Set(fresh.filter((c) => c.outcome === "denied").map(deniedReason))];
  const limited = fresh.filter((c) => c.outcome === "limit").length;
  const head = said.length > 0 ? cap(said.join(", ")) : null;
  const steps = stepList(s);
  const starts = steps.flatMap((x) => (x.started_at ? [Date.parse(x.started_at)] : []));
  const ends = steps.flatMap((x) => (x.finished_at ? [Date.parse(x.finished_at)] : []));
  const ms = starts.length > 0 && ends.length > 0 ? Math.max(0, Math.max(...ends) - Math.min(...starts)) : null;
  const base = head ?? (ms === null ? "Worked on it" : `Worked for ${formatWorked(ms)}`);
  const notes = [
    ...(failed > 0 ? [`${failed} failed`] : []),
    ...(denied.length > 0 ? [`${denied.length} denied: ${denied.join("; ")}`] : []),
    ...(limited > 0 ? [`${limited} stopped at the call limit`] : []),
  ];
  return [base, ...notes].join(" · ");
}

/** The step the run is on, in the present tense; null before the first step row arrives. */
export function currentLabel(s: TrackerState): string | null {
  const steps = stepList(s).filter((x: StepView) => x.skill !== null);
  const live = [...steps].reverse().find((x) => x.status === "running") ?? steps[steps.length - 1];
  return live === undefined ? null : (live.present ?? live.label);
}
