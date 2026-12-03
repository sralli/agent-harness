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
  parent_step_id: string | null;
  subtask_id: string | null;
}

export interface Excerpt { sourceId: string; text: string }
export interface Claim { id: string; text: string; excerpt: Excerpt | null } // null: no excerpt, shown as Unverified
export interface SavedInfo { kind: string | null; title: string | null; content: Record<string, string> | null; claims: Claim[] }
export interface ToolCallView { callId: string; tool: string; done: boolean }
export interface Lane { subtaskId: string; label: string; status: string }

export interface TrackerState {
  steps: Record<string, StepView>;
  saved: Record<string, SavedInfo>; // keyed "id@version"
  staleRefs: Record<string, string>; // "id@version" -> reason, from artifact.stale
  calls: ToolCallView[];
  codeStatus: Record<string, string>; // code_hash -> started | finished status
  lanes: Record<string, Lane>;
  mode: string | null;
  executionMode: string | null; // code or tools, from the run record
  recovery: { running: boolean; resumed: string[]; settled: string[] } | null;
  openClaim: string | null;
  error: string | null; // a failed history load; part of the state so the view re-renders
}

export const emptyTracker: TrackerState = {
  steps: {}, saved: {}, staleRefs: {}, calls: [], codeStatus: {}, lanes: {}, mode: null, executionMode: null, recovery: null, openClaim: null, error: null,
};

export type TrackerEvent =
  | { type: "STATE_SNAPSHOT"; snapshot: { steps?: Record<string, unknown> } }
  | { type: "STATE_DELTA"; delta: { op: string; path: string; value?: unknown }[] }
  | { type: "TOOL_CALL_START"; toolCallId: string; toolCallName: string }
  | { type: "TOOL_CALL_END"; toolCallId: string }
  | { type: "CUSTOM"; name: string; value: unknown }
  | { type: "RUN_STARTED" | "RUN_FINISHED" | "RUN_ERROR" | "TEXT_MESSAGE_START" | "TEXT_MESSAGE_CONTENT" | "TEXT_MESSAGE_END" | "MESSAGES_SNAPSHOT" };

const str = (v: unknown): string | null => (typeof v === "string" ? v : null);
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
    next_action: str(o.next_action), code_hash: str(o.code_hash), parent_step_id: str(o.parent_step_id), subtask_id: str(o.subtask_id),
  };
}

export const refKey = (r: VersionRef): string => `${r.id}@${r.version}`;

function putStep(steps: Record<string, StepView>, s: StepView): Record<string, StepView> {
  const old = steps[s.step_id];
  return old !== undefined && old.seq > s.seq ? steps : { ...steps, [s.step_id]: s }; // an older row never overwrites a newer one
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
      const info: SavedInfo = { kind: str(p.kind), title: str(p.title), content: content(p.content), claims: claims(p.claims) };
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
    case "TOOL_CALL_START":
      return { ...s, calls: [...s.calls, { callId: e.toolCallId, tool: e.toolCallName, done: false }] };
    case "TOOL_CALL_END":
      return { ...s, calls: s.calls.map((c) => (c.callId === e.toolCallId ? { ...c, done: true } : c)) };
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
  tool_calls?: unknown[]; // [{ call_key, tool }]
  artifacts?: unknown[]; // [{ artifact_id, version, kind, title, content, claims, status, stale_reason }]
  mode?: string | null;
  execution_mode?: string | null;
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
  for (const c of h.tool_calls ?? []) {
    const o = obj(c);
    const id = str(o.call_key), tool = str(o.tool);
    if (id !== null && tool !== null) s = { ...s, calls: [...s.calls, { callId: id, tool, done: true }] };
  }
  if (typeof h.mode === "string") s = { ...s, mode: h.mode };
  if (typeof h.execution_mode === "string") s = { ...s, executionMode: h.execution_mode };
  if (h.recovery) s = custom(s, "recovery.finished", h.recovery);
  return s;
}

// ---- View-models -------------------------------------------------------------------

export type Mark = "fresh" | "stale" | "blocked";
export interface OutputView { id: string; version: number; kind: string; title: string | null; mark: Mark; reason: string | null; stepId: string }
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
      byRef.set(key, { id: r.id, version: r.version, kind: info?.kind ?? "Unknown kind", title: info?.title ?? null, mark, reason, stepId: step.step_id });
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

export interface Activity {
  currentSkill: string | null;
  currentCodeHash: string | null;
  calls: ToolCallView[];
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

const WAITING_FOR: Record<string, string> = { ask_user: "selection", approve: "approval", request_approval: "approval" };

/** "waiting for <what>" when a person must act, "done" for a step that ends its run, else the recorded action. */
export function nextLabel(s: StepView): string {
  if (s.status === "waiting") return `waiting for ${WAITING_FOR[s.next_action ?? ""] ?? s.next_action ?? "a person"}`;
  if (s.status === "blocked" && s.blocker?.startsWith("missing: ")) return `waiting for ${s.blocker.slice(9)}`;
  if (s.next_action !== null) return s.next_action;
  if (s.status === "blocked") return "waiting for a decision";
  return s.status === "done" ? "done" : "Unknown";
}
