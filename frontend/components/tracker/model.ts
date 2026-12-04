// Pure tracker model: wire events in, panel view-models out. No React, no network, no clock.
// Steps, Outputs marks and sub-agent lanes come from step records, so a reload (history) shows the
// same as the live stream. SDK calls, the model-mode badge and claim excerpts exist only on live
// events (see the WP23 PR for the payload shapes this reads).

export type StepStatus = "done" | "running" | "blocked" | "stale" | "waiting" | "partial" | "failed";
export interface VersionRef { id: string; version: number }

export interface StepView {
  step_id: string;
  seq: number;
  phase: string;
  status: StepStatus | string; // an unknown status is shown as it came, never mapped to "done"
  agent: string;
  skill: string | null;
  blocker: string | null;
  input_versions: VersionRef[];
  outputs: VersionRef[];
  next_action: string | null;
  code_hash: string | null;
  code_source: string | null; // model, script or fallback: who wrote the code the step ran
  fallback_reason: string | null;
  parent_step_id: string | null;
  subtask_id: string | null;
  label: string | null; // the human verb for the skill, from the backend label map
  present: string | null; // the same in the present tense, shown while the step runs
  started_at: string | null;
  finished_at: string | null;
}

export interface Excerpt { sourceId: string; text: string }
export interface Claim { id: string; text: string; excerpt: Excerpt | null } // null: no excerpt, shown as Unverified
export interface NamedRef { id: string; version: number; name: string }
export interface FieldCounts { complete: number; missing: number; needs_counsel: number }
export interface SavedInfo {
  kind: string | null; name: string | null; detail: string | null; madeFrom: NamedRef[]; fieldCounts: FieldCounts | null;
  content: Record<string, string> | null; claims: Claim[];
}
export type CallOutcome = "ok" | "denied" | "failed" | "limit";
export interface CallView { callId: string; tool: string; stepId: string | null; argsSummary: string; argsHash: string; outcome: CallOutcome; reason: string | null }

/** The same ask: the same tool with the same whole arguments (their hash, never the shortened summary). A call with no hash is its own ask. */
export const askKey = (c: CallView): string => (c.argsHash === "" ? c.callId : `${c.tool} ${c.argsHash}`);

/** The asks that some call answered: a failed call whose retry worked is recovered, not failed. */
export const answeredAsks = (calls: CallView[]): Set<string> => new Set(calls.filter((c) => c.outcome === "ok").map(askKey));

/** How many different asks the calls made. */
export const distinctAsks = (calls: CallView[]): number => new Set(calls.map(askKey)).size;
export interface Ref { id: string; version: number; kind: string; name: string | null } // name: from the backend label map
export interface ChangeSummary {
  changes: { id: string; title: string }[]; rerun: Ref[]; blocked: Ref[]; kept: Ref[]; approvalsCancelled: Ref[];
  counselQuestions: string[]; recheckAvailable: boolean;
}
export interface ChangeResult { summary: string; shortlistChanged: boolean; stillBlocked: Ref[] }
export interface Route { agent: string; reason: string | null }
export interface Compaction { stepId: string | null; kind: string; beforeTokens: number; afterTokens: number }
export interface Lane { subtaskId: string; label: string; status: string }

export interface TrackerState {
  steps: Record<string, StepView>;
  saved: Record<string, SavedInfo>; // keyed "id@version"
  staleRefs: Record<string, string>; // "id@version" -> reason, from artifact.stale
  calls: CallView[];
  route: Route | null;
  change: ChangeSummary | null; // the change.summary event of a change command
  changeResult: ChangeResult | null; // the change.result event of a recheck run
  codeStatus: Record<string, string>; // code_hash -> started | finished status
  lanes: Record<string, Lane>;
  compactions: Compaction[]; // context.compacted events: old tool results trimmed or summarised
  mode: string | null;
  executionMode: string | null; // code or tools, from the run record
  recovery: { running: boolean; resumed: string[]; settled: string[] } | null;
  phaseOrder: string[]; // the agent manifest's phase names, in order (from the history); empty until it loads
  openClaim: string | null;
  error: string | null; // a failed history load; part of the state so the view re-renders
}

export const emptyTracker: TrackerState = {
  steps: {}, saved: {}, staleRefs: {}, calls: [], route: null, change: null, changeResult: null, codeStatus: {}, lanes: {}, compactions: [], mode: null, executionMode: null, recovery: null, phaseOrder: [], openClaim: null, error: null,
};

export type TrackerEvent =
  | { type: "STATE_SNAPSHOT"; snapshot: { steps?: Record<string, unknown> } }
  | { type: "STATE_DELTA"; delta: { op: string; path: string; value?: unknown }[] }
  | { type: "CUSTOM"; name: string; value: unknown }
  | { type: "RUN_STARTED" | "RUN_FINISHED" | "RUN_ERROR" | "TEXT_MESSAGE_START" | "TEXT_MESSAGE_CONTENT" | "TEXT_MESSAGE_END" | "MESSAGES_SNAPSHOT" };

const str = (v: unknown): string | null => (typeof v === "string" ? v : null);
const num = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);
const strList = (v: unknown): string[] => (Array.isArray(v) ? v.filter((x): x is string => typeof x === "string") : []);
const obj = (v: unknown): Record<string, unknown> => (typeof v === "object" && v !== null && !Array.isArray(v) ? (v as Record<string, unknown>) : {});

function refs(v: unknown): VersionRef[] {
  if (!Array.isArray(v)) return [];
  return v.flatMap((r) => {
    const o = obj(r);
    return typeof o.id === "string" && typeof o.version === "number" ? [{ id: o.id, version: o.version }] : [];
  });
}

/** Read one step record; null when the fields the tracker cannot guess are missing. */
export function parseStep(v: unknown): StepView | null {
  const o = obj(v);
  if (typeof o.step_id !== "string" || typeof o.seq !== "number" || typeof o.status !== "string") return null;
  return {
    step_id: o.step_id, seq: o.seq, status: o.status, phase: str(o.phase) ?? "Unknown", agent: str(o.agent) ?? "Unknown",
    skill: str(o.skill), blocker: str(o.blocker), input_versions: refs(o.input_versions), outputs: refs(o.outputs),
    next_action: str(o.next_action), code_hash: str(o.code_hash), code_source: str(o.code_source), fallback_reason: str(o.fallback_reason), parent_step_id: str(o.parent_step_id), subtask_id: str(o.subtask_id),
    label: str(o.label), present: str(o.present), started_at: str(o.started_at), finished_at: str(o.finished_at),
  };
}

export const refKey = (r: VersionRef): string => `${r.id}@${r.version}`;

function putStep(steps: Record<string, StepView>, s: StepView): Record<string, StepView> {
  const old = steps[s.step_id];
  return old !== undefined && old.seq > s.seq ? steps : { ...steps, [s.step_id]: s }; // an older row never overwrites a newer one
}

function namedRefs(v: unknown): NamedRef[] {
  if (!Array.isArray(v)) return [];
  return v.flatMap((r) => {
    const o = obj(r);
    return typeof o.id === "string" && typeof o.version === "number" && typeof o.name === "string" ? [{ id: o.id, version: o.version, name: o.name }] : [];
  });
}

function kindRefs(v: unknown): Ref[] {
  if (!Array.isArray(v)) return [];
  return v.flatMap((r) => {
    const o = obj(r);
    return typeof o.id === "string" && typeof o.version === "number" ? [{ id: o.id, version: o.version, kind: str(o.kind) ?? "", name: str(o.name) }] : [];
  });
}

function fieldCounts(v: unknown): FieldCounts | null {
  const o = obj(v);
  return typeof o.complete === "number" && typeof o.missing === "number" && typeof o.needs_counsel === "number"
    ? { complete: o.complete, missing: o.missing, needs_counsel: o.needs_counsel } : null;
}

const OUTCOMES = new Set(["ok", "denied", "failed", "limit"]);

function parseCall(o: Record<string, unknown>): CallView | null {
  const callId = str(o.call_key ?? o.call_id), tool = str(o.tool), outcome = str(o.outcome);
  if (callId === null || tool === null || outcome === null || !OUTCOMES.has(outcome)) return null; // an unknown outcome is not shown as ok
  return { callId, tool, stepId: str(o.step_id), argsSummary: str(o.args_summary) ?? "", argsHash: str(o.args_hash) ?? "", outcome: outcome as CallOutcome, reason: str(o.reason) };
}

function parseChange(p: Record<string, unknown>): ChangeSummary | null {
  if (!Array.isArray(p.changes)) return null;
  const changes = p.changes.flatMap((c) => {
    const o = obj(c);
    return typeof o.id === "string" && typeof o.title === "string" ? [{ id: o.id, title: o.title }] : [];
  });
  return {
    changes, rerun: kindRefs(p.rerun), blocked: kindRefs(p.blocked), kept: kindRefs(p.kept), approvalsCancelled: kindRefs(p.approvals_cancelled),
    counselQuestions: strList(p.counsel_questions), recheckAvailable: p.recheck_available === true,
  };
}

function claims(v: unknown): Claim[] {
  if (!Array.isArray(v)) return [];
  return v.flatMap((c) => {
    const o = obj(c);
    if (typeof o.id !== "string" || typeof o.text !== "string") return [];
    const e = obj(o.excerpt);
    const excerpt = typeof e.source_id === "string" && typeof e.text === "string" ? { sourceId: e.source_id, text: e.text } : null;
    return [{ id: o.id, text: o.text, excerpt }];
  });
}

function content(v: unknown): Record<string, string> | null {
  const o = obj(v);
  const entries = Object.entries(o);
  return entries.length > 0 && entries.every(([, x]) => typeof x === "string") ? (o as Record<string, string>) : null;
}

function custom(state: TrackerState, name: string, value: unknown): TrackerState {
  const p = obj(value);
  const s = typeof p.mode === "string" ? { ...state, mode: p.mode } : state; // every event names the model mode
  switch (name) {
    case "artifact.saved": {
      const id = str(p.artifact_id), version = p.version;
      if (id === null || typeof version !== "number") return s;
      const old = s.saved[`${id}@${version}`];
      const madeFrom = namedRefs(p.made_from);
      const info: SavedInfo = { // a later event adds to what an earlier one said and never blanks it
        kind: str(p.kind) ?? old?.kind ?? null, name: str(p.name) ?? old?.name ?? null, detail: str(p.detail) ?? old?.detail ?? null,
        madeFrom: madeFrom.length > 0 ? madeFrom : (old?.madeFrom ?? []), fieldCounts: fieldCounts(p.field_counts) ?? old?.fieldCounts ?? null,
        content: content(p.content) ?? old?.content ?? null, claims: claims(p.claims).length > 0 ? claims(p.claims) : (old?.claims ?? []),
      };
      return { ...s, saved: { ...s.saved, [`${id}@${version}`]: info } };
    }
    case "artifact.stale": {
      const id = str(p.artifact_id), version = p.version;
      if (id === null || typeof version !== "number") return s;
      return { ...s, staleRefs: { ...s.staleRefs, [`${id}@${version}`]: str(p.reason) ?? "Unknown reason" } };
    }
    case "code.started": {
      const h = str(p.code_hash);
      const mode = str(p.mode);
      return h === null ? s : { ...s, codeStatus: { ...s.codeStatus, [h]: "running" }, mode: mode ?? s.mode };
    }
    case "code.finished": {
      const h = str(p.code_hash);
      return h === null ? s : { ...s, codeStatus: { ...s.codeStatus, [h]: str(p.status) ?? "Unknown" } };
    }
    case "subagent.started":
    case "subagent.finished": {
      const id = str(p.subtask_id);
      if (id === null) return s;
      const status = name === "subagent.started" ? "running" : (str(p.status) ?? "Unknown");
      return { ...s, lanes: { ...s.lanes, [id]: { subtaskId: id, label: str(p.label) ?? s.lanes[id]?.label ?? id, status } } };
    }
    case "tool.call": {
      const call = parseCall(p);
      if (call === null || s.calls.some((c) => c.callId === call.callId)) return s; // a replayed call shows once
      return { ...s, calls: [...s.calls, call] };
    }
    case "context.compacted": {
      const kind = str(p.kind);
      const before = num(p.before_tokens);
      const after = num(p.after_tokens);
      if (kind === null || before === null || after === null) return s;
      return { ...s, compactions: [...s.compactions, { stepId: str(p.step_id), kind, beforeTokens: before, afterTokens: after }] };
    }
    case "route.decided": {
      const agent = str(p.agent);
      return agent === null ? s : { ...s, route: { agent, reason: str(p.reason) } };
    }
    case "change.summary": {
      const change = parseChange(p);
      return change === null ? s : { ...s, change };
    }
    case "change.result": {
      const summary = str(p.summary);
      return summary === null ? s : { ...s, changeResult: { summary, shortlistChanged: p.shortlist_changed === true, stillBlocked: kindRefs(p.still_blocked) } };
    }
    case "recovery.started":
      return { ...s, recovery: { running: true, resumed: [], settled: [] } };
    case "recovery.finished":
      return { ...s, recovery: { running: false, resumed: strList(p.resumed), settled: strList(p.settled) } };
    default:
      return s;
  }
}

export function reduceTracker(s: TrackerState, e: TrackerEvent): TrackerState {
  switch (e.type) {
    case "STATE_SNAPSHOT": {
      let steps = s.steps;
      for (const raw of Object.values(e.snapshot.steps ?? {})) {
        const step = parseStep(raw);
        if (step !== null) steps = putStep(steps, step);
      }
      return { ...s, steps };
    }
    case "STATE_DELTA": {
      let steps = s.steps;
      for (const op of e.delta) {
        if (!op.path.startsWith("/steps/") || op.op === "remove") continue; // step rows are append-only
        const step = parseStep(op.value);
        if (step !== null) steps = putStep(steps, step);
      }
      return { ...s, steps };
    }
    case "CUSTOM":
      return custom(s, e.name, e.value);
    default:
      return s;
  }
}

/** What GET /runs/{id}/history returns for the tracker: step rows plus the saved tool-call log,
 * saved artifacts, the model mode and what recovery resumed and settled. Everything but `steps`
 * is optional; an absent part shows as Unknown, never as empty-and-fine. */
export interface RunHistoryView {
  steps: Record<string, unknown>;
  tool_calls?: unknown[]; // [{ call_key, tool, step_id, args_summary, args_hash, outcome }]
  artifacts?: unknown[]; // [{ artifact_id, version, kind, name, detail, made_from, content, status, stale_reason }]
  mode?: string | null;
  execution_mode?: string | null;
  phase_order?: string[];
  recovery?: { resumed?: unknown; settled?: unknown } | null;
}

/** Reload path: the same reducer as the live path, fed the persisted records. */
export function fromHistory(h: RunHistoryView): TrackerState {
  let s = reduceTracker(emptyTracker, { type: "STATE_SNAPSHOT", snapshot: { steps: h.steps } });
  for (const a of h.artifacts ?? []) {
    const o = obj(a);
    s = custom(s, "artifact.saved", o);
    if (o.status === "stale") s = custom(s, "artifact.stale", { artifact_id: o.artifact_id, version: o.version, reason: o.stale_reason });
  }
  for (const c of h.tool_calls ?? []) s = custom(s, "tool.call", obj(c));
  if (typeof h.mode === "string") s = { ...s, mode: h.mode };
  if (typeof h.execution_mode === "string") s = { ...s, executionMode: h.execution_mode };
  if (Array.isArray(h.phase_order)) s = { ...s, phaseOrder: strList(h.phase_order) };
  if (h.recovery) s = custom(s, "recovery.finished", h.recovery);
  return s;
}

// ---- View-models -------------------------------------------------------------------

export type Mark = "fresh" | "stale" | "blocked";
export interface OutputView {
  id: string; version: number; kind: string; name: string; detail: string | null; mark: Mark; reason: string | null; stepId: string;
  madeFrom: NamedRef[]; fieldCounts: FieldCounts | null;
}
export interface OutputGroup { id: string; kind: string; latest: OutputView; older: OutputView[] }

export function stepList(s: TrackerState): StepView[] {
  return Object.values(s.steps).sort((a, b) => a.seq - b.seq);
}

/** Every output any step lists, one entry per id@version, marked from its producing step. */
export function outputs(s: TrackerState): OutputGroup[] {
  const byRef = new Map<string, OutputView>();
  for (const step of stepList(s)) {
    for (const r of step.outputs) {
      const key = refKey(r);
      const info = s.saved[key];
      const staleReason = s.staleRefs[key] ?? (step.status === "stale" ? (step.blocker ?? "Unknown reason") : null);
      const mark: Mark = step.status === "blocked" ? "blocked" : staleReason !== null ? "stale" : "fresh";
      const reason = mark === "blocked" ? (step.blocker ?? "Unknown reason") : staleReason;
      const madeFrom = info?.madeFrom.length ? info.madeFrom : step.input_versions.map((i) => ({ ...i, name: nameOfRef(s, i) }));
      byRef.set(key, {
        id: r.id, version: r.version, kind: info?.kind ?? "Unknown kind", name: info?.name ?? (info?.kind ? kindName(info.kind) : humanizeKind(null)), detail: info?.detail ?? null,
        mark, reason, stepId: step.step_id, madeFrom, fieldCounts: info?.fieldCounts ?? null,
      });
    }
  }
  const groups = new Map<string, OutputView[]>();
  for (const v of byRef.values()) groups.set(v.id, [...(groups.get(v.id) ?? []), v]);
  return [...groups.entries()].map(([id, vs]) => {
    const sorted = [...vs].sort((a, b) => b.version - a.version);
    return { id, kind: sorted[0].kind, latest: sorted[0], older: sorted.slice(1) };
  });
}

export interface FieldChange { field: string; before: string | null; after: string | null } // null: absent in that version

/** v-against-v view. Null when either version's content was never sent (shown as Unknown, not guessed). */
export function compareVersions(s: TrackerState, id: string, from: number, to: number): FieldChange[] | null {
  const a = s.saved[`${id}@${from}`]?.content, b = s.saved[`${id}@${to}`]?.content;
  if (!a || !b) return null;
  return [...new Set([...Object.keys(a), ...Object.keys(b)])].sort()
    .filter((f) => a[f] !== b[f])
    .map((f) => ({ field: f, before: a[f] ?? null, after: b[f] ?? null }));
}

/** Kind names as the backend label map writes them (domain/labels.py); used only when no name came with the ref. */
const KIND_NAMES: Record<string, string> = {
  "feature-matrix": "Claim chart", recommendations: "Recommendations", selection: "Your selection", experiment: "Proposed customer test",
  "field-validation": "Field checks", counsel_packet: "Counsel packet", form: "Form", "prior-art-families": "Prior-art families",
  "gap-questions": "Gap questions", "competitor-matrix": "Competitor matrix", "company-list": "Companies", "page-check": "Page checks",
  approval: "Approval to send packet",
};

/** A person's name for a kind when the backend sent none: `invention-record-inv-1` is "Invention record · INV-1". */
export function kindName(kind: string): string {
  const inv = /^invention-record-(.+)$/.exec(kind);
  return inv ? `Invention record · ${inv[1].toUpperCase()}` : (KIND_NAMES[kind] ?? humanizeKind(kind));
}

/** The name the backend sent, else the saved name for the version, else a name from the kind, else the bare id. */
export function nameOfRef(s: TrackerState, r: { id: string; version: number; kind?: string; name?: string | null }): string {
  return r.name ?? s.saved[refKey(r)]?.name ?? (r.kind ? kindName(r.kind) : r.id);
}

export function humanizeKind(kind: string | null): string {
  if (kind === null || kind === "") return "Unknown kind";
  const words = kind.replace(/[-_]+/g, " ").trim();
  return words.charAt(0).toUpperCase() + words.slice(1);
}

export interface Activity {
  currentSkill: string | null;
  currentCodeHash: string | null;
  calls: CallView[];
  lanes: Lane[];
  mode: string | null;
  executionMode: string | null;
}

export function activity(s: TrackerState): Activity {
  const running = stepList(s).filter((x) => x.status === "running" && x.subtask_id === null).at(-1) ?? null;
  const fromSteps = new Map<string, Lane>();
  for (const st of stepList(s)) {
    if (st.subtask_id !== null) fromSteps.set(st.subtask_id, { subtaskId: st.subtask_id, label: st.skill ?? st.phase, status: st.status });
  }
  const lanes = { ...Object.fromEntries(fromSteps), ...s.lanes }; // live events add labels; step rows give the reload
  return { currentSkill: running?.skill ?? null, currentCodeHash: running?.code_hash ?? null, calls: s.calls, lanes: Object.values(lanes), mode: s.mode, executionMode: s.executionMode };
}

/** Why?: the excerpt behind a claim, or Unverified when none was recorded. */
export function whyFor(s: TrackerState, claimId: string): { claim: Claim; ref: string } | null {
  for (const [ref, info] of Object.entries(s.saved)) {
    const claim = info.claims.find((c) => c.id === claimId);
    if (claim) return { claim, ref };
  }
  return null;
}

export function allClaims(s: TrackerState): { ref: string; claim: Claim }[] {
  return Object.entries(s.saved).flatMap(([ref, i]) => i.claims.map((claim) => ({ ref, claim })));
}
