// View-models over the tracker state: merged step rows, phases, call groups and the facts the
// scenario cards read. Pure functions; no React, no clock.
import { answeredAsks, askKey, distinctAsks, humanizeKind, outputs, stepList, type CallView, type Compaction, type FieldCounts, type OutputGroup, type StepView, type TrackerState, type VersionRef } from "./model";

export interface CallGroup { tool: string; count: number }
export interface StepRow {
  id: string; label: string; status: string; agent: string; phase: string; blocker: string | null; durationMs: number | null;
  codeLabel: string | null; groups: CallGroup[]; problems: CallView[]; callCount: number; outputs: VersionRef[]; calls: CallView[];
}

// A skill step is followed by a glue row that only moves the loop to the next phase. It adds no
// information a person needs, so it folds into the step before it.
const isGlue = (s: StepView): boolean => s.skill === null && s.status === "done";

/** How the step's code was written, in a few words: "model code", "script" or "fallback (why)". */
export function codeLabel(s: StepView): string | null {
  if (s.code_source === "model") return "model code";
  if (s.code_source === "script") return "script";
  if (s.code_source === "fallback") return s.fallback_reason === null ? "fallback" : `fallback (${s.fallback_reason})`;
  return null;
}

export function groupCalls(calls: CallView[]): CallGroup[] {
  const counts = new Map<string, number>();
  for (const c of calls) counts.set(c.tool, (counts.get(c.tool) ?? 0) + 1);
  return [...counts].map(([tool, count]) => ({ tool, count }));
}

function duration(s: StepView): number | null {
  if (s.started_at === null || s.finished_at === null) return null;
  const ms = Date.parse(s.finished_at) - Date.parse(s.started_at);
  return Number.isNaN(ms) || ms < 0 ? null : ms;
}

/**
 * A step that waits for a person ("missing: selection") is waiting, and done once the person answered
 * and later steps ran; red is for work that is blocked or failed.
 */
/** The blocker the server writes on a step that Stop ended. */
export const STOPPED = "stopped by you";

export function shownStatus(step: StepView, all: StepView[]): string {
  if (step.status === "failed" && step.blocker === STOPPED) return "stopped"; // the person ended it: not a fault
  if (step.status !== "blocked" || step.blocker === null || !step.blocker.startsWith("missing: ")) return step.status;
  return all.some((x) => x.seq > step.seq) ? "done" : "waiting";
}

export function stepRows(s: TrackerState): StepRow[] {
  const steps = stepList(s);
  const answered = answeredAsks(s.calls); // a failed call that a retry answered shows no problem
  const owner = new Map<string, string>(); // step id -> the visible row that shows it
  let last: string | null = null;
  for (const st of steps) {
    if (isGlue(st) && last !== null) owner.set(st.step_id, last);
    else { owner.set(st.step_id, st.step_id); last = st.step_id; }
  }
  return steps.filter((st) => owner.get(st.step_id) === st.step_id).map((st) => {
    const calls = s.calls.filter((c) => c.stepId !== null && owner.get(c.stepId) === st.step_id);
    const status = shownStatus(st, steps);
    return {
      // a wait for a person ("missing: selection") is over once the step shows done
      id: st.step_id, label: st.label ?? humanizeKind(st.phase), status, agent: st.agent, phase: st.phase, blocker: status === "done" ? null : st.blocker,
      durationMs: duration(st), codeLabel: codeLabel(st), groups: groupCalls(calls), problems: calls.filter((c) => c.outcome !== "ok" && !answered.has(askKey(c))), callCount: calls.length, outputs: st.outputs, calls,
    };
  });
}

export function formatDuration(ms: number | null): string {
  return ms === null ? "" : `${(ms / 1000).toFixed(1)} s`;
}

/** "under 1 s", "7 s" (whole seconds), "1 min 5 s". */
export function formatWorked(ms: number): string {
  if (ms < 1000) return "under 1 s";
  const total = Math.round(ms / 1000);
  return total < 60 ? `${total} s` : `${Math.floor(total / 60)} min ${total % 60} s`;
}

export interface TurnSummary { ms: number | null; steps: number; calls: number; distinct: number; outputs: number }

export function turnSummary(s: TrackerState): TurnSummary {
  const steps = stepList(s);
  const starts = steps.flatMap((x) => (x.started_at ? [Date.parse(x.started_at)] : []));
  const ends = steps.flatMap((x) => (x.finished_at ? [Date.parse(x.finished_at)] : []));
  const ms = starts.length > 0 && ends.length > 0 ? Math.max(0, Math.max(...ends) - Math.min(...starts)) : null;
  return { ms, steps: stepRows(s).length, calls: s.calls.length, distinct: distinctAsks(s.calls), outputs: outputs(s).length };
}

export function summaryLine(t: TurnSummary): string {
  const plural = (n: number, w: string) => `${n} ${w}${n === 1 ? "" : "s"}`;
  const worked = t.ms === null ? "Working" : `Worked for ${formatWorked(t.ms)}`;
  return `${worked} · ${plural(t.steps, "step")} · ${plural(t.calls, "tool call")}${t.distinct < t.calls ? `, ${t.distinct} distinct` : ""} · ${plural(t.outputs, "output")}`;
}

export interface Phase { phase: string; label: string; steps: number; status: string; reason: string | null }

/** The reason a step cannot go on, in plain words. "missing: x" is a wait for a person, not a failure. */
export function blockerReason(blocker: string | null): string | null {
  if (blocker === null) return null;
  return blocker.startsWith("missing: ") ? `Waiting for ${blocker.slice(9)}` : blocker;
}

const RANK = ["blocked", "failed", "stopped", "stale", "waiting", "partial", "running", "done"]; // the worst status shows for a phase

export function phases(s: TrackerState): Phase[] {
  const byPhase = new Map<string, StepView[]>();
  for (const st of stepList(s)) byPhase.set(st.phase, [...(byPhase.get(st.phase) ?? []), st]);
  const rank = (phase: string): number => { const i = s.phaseOrder.indexOf(phase); return i < 0 ? s.phaseOrder.length : i; };
  const ordered = [...byPhase].sort((a, b) => rank(a[0]) - rank(b[0])); // the sort is stable: phases the manifest does not list keep their order
  return ordered.map(([phase, group]) => {
    const everyStep = stepList(s);
    const shown = (x: StepView) => shownStatus(x, everyStep);
    const worst = [...group].sort((a, b) => RANK.indexOf(shown(a)) - RANK.indexOf(shown(b)))[0];
    const blocked = group.find((x) => x.blocker !== null && shown(x) !== "done");
    return { phase, label: humanizeKind(phase), steps: group.filter((x) => x.skill !== null).length, status: shown(worst), reason: blockerReason(blocked?.blocker ?? null) };
  });
}

/** The kinds `/recheck` rebuilds (backend recheck_command.HANDLED). Another stale kind is reported by the
 * recheck as "not rechecked by the app", so it must not keep the button alive. */
export const RECHECKED: ReadonlySet<string> = new Set(["feature-matrix", "recommendations", "form", "counsel_packet", "field-validation"]);

/**
 * Offer the recheck button while the newest version of any output is stale, or is blocked by a
 * change (a change keeps the skill on the step it blocks; a run that ends blocked has none).
 * An output a recheck replaced is current again, so the button goes away.
 */
export function needsRecheck(s: TrackerState): boolean {
  return outputs(s).some((g) => RECHECKED.has(g.kind) && (g.latest.mark === "stale" || (g.latest.mark === "blocked" && s.steps[g.latest.stepId]?.skill != null)));
}

export interface OutputChip { id: string; name: string; version: number }

export function outputChips(s: TrackerState): OutputChip[] {
  return outputs(s).map((g) => ({ id: g.id, name: g.latest.name, version: g.latest.version }));
}

export interface FormStatus { id: string; name: string; counts: FieldCounts }

/** Forms and packets whose fields have a status, newest version of each. */
export function formStatuses(s: TrackerState): FormStatus[] {
  return outputs(s).flatMap((g: OutputGroup) => (g.latest.fieldCounts ? [{ id: g.id, name: g.latest.name, counts: g.latest.fieldCounts }] : []));
}

export interface BlockedCall { callId: string; tool: string; agent: string | null }

export function blockedCalls(s: TrackerState): BlockedCall[] {
  return s.calls.filter((c) => c.outcome === "denied").map((c) => ({ callId: c.callId, tool: c.tool, agent: (c.stepId && s.steps[c.stepId]?.agent) || null }));
}

export interface PartialInfo { limit: boolean; saved: string[]; unverified: string[] }

/** A run that stopped short: what was saved, and what the steps say stays open. */
export function partialInfo(s: TrackerState): PartialInfo | null {
  const limit = s.calls.some((c) => c.outcome === "limit");
  const partial = stepList(s).filter((x) => x.status === "partial");
  if (!limit && partial.length === 0) return null;
  const reasons = partial.flatMap((x) => (x.blocker ? [x.blocker] : []));
  return { limit, saved: outputs(s).map((g) => g.latest.name), unverified: reasons };
}

const tokens = (n: number): string => (n >= 1000 ? `${Math.round(n / 1000)}k` : String(n));

/** One line for a context.compacted event, e.g. "Trimmed old tool results: 52k to 18k tokens". */
export function compactionLine(c: Compaction): string {
  const sizes = `${tokens(c.beforeTokens)} to ${tokens(c.afterTokens)} tokens`;
  switch (c.kind) {
    case "trim": return `Trimmed old tool results: ${sizes}`;
    case "idle": return `Trimmed old tool results after a pause: ${sizes}`;
    case "summary": return `Summarised earlier tool calls: ${sizes}`;
    case "summary_skipped": return `Could not summarise earlier tool calls; kept the trimmed history (${tokens(c.afterTokens)} tokens)`;
    default: return `Context compacted (${c.kind}): ${sizes}`;
  }
}
