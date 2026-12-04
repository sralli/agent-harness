// View-models over the tracker state: merged step rows, phases, call groups and the facts the
// scenario cards read. Pure functions; no React, no clock.
import { humanizeKind, outputs, stepList, type CallView, type FieldCounts, type OutputGroup, type StepView, type TrackerState, type VersionRef } from "./model";

export interface CallGroup { tool: string; count: number }
export interface StepRow {
  id: string; label: string; status: string; agent: string; phase: string; blocker: string | null; durationMs: number | null;
  groups: CallGroup[]; problems: CallView[]; callCount: number; outputs: VersionRef[];
}

// A skill step is followed by a glue row that only moves the loop to the next phase. It adds no
// information a person needs, so it folds into the step before it.
const isGlue = (s: StepView): boolean => s.skill === null && s.status === "done";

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

export function stepRows(s: TrackerState): StepRow[] {
  const steps = stepList(s);
  const owner = new Map<string, string>(); // step id -> the visible row that shows it
  let last: string | null = null;
  for (const st of steps) {
    if (isGlue(st) && last !== null) owner.set(st.step_id, last);
    else { owner.set(st.step_id, st.step_id); last = st.step_id; }
  }
  return steps.filter((st) => owner.get(st.step_id) === st.step_id).map((st) => {
    const calls = s.calls.filter((c) => c.stepId !== null && owner.get(c.stepId) === st.step_id);
    return {
      id: st.step_id, label: st.label ?? humanizeKind(st.phase), status: st.status, agent: st.agent, phase: st.phase, blocker: st.blocker,
      durationMs: duration(st), groups: groupCalls(calls), problems: calls.filter((c) => c.outcome !== "ok"), callCount: calls.length, outputs: st.outputs,
    };
  });
}

export function formatDuration(ms: number | null): string {
  return ms === null ? "" : `${(ms / 1000).toFixed(1)} s`;
}

export interface TurnSummary { seconds: number | null; steps: number; calls: number; outputs: number }

export function turnSummary(s: TrackerState): TurnSummary {
  const steps = stepList(s);
  const starts = steps.flatMap((x) => (x.started_at ? [Date.parse(x.started_at)] : []));
  const ends = steps.flatMap((x) => (x.finished_at ? [Date.parse(x.finished_at)] : []));
  const seconds = starts.length > 0 && ends.length > 0 ? Math.max(0, Math.round((Math.max(...ends) - Math.min(...starts)) / 1000)) : null;
  return { seconds, steps: stepRows(s).length, calls: s.calls.length, outputs: outputs(s).length };
}

export function summaryLine(t: TurnSummary): string {
  const plural = (n: number, w: string) => `${n} ${w}${n === 1 ? "" : "s"}`;
  const worked = t.seconds === null ? "Working" : `Worked for ${t.seconds} s`;
  return `${worked} · ${plural(t.steps, "step")} · ${plural(t.calls, "tool call")} · ${plural(t.outputs, "output")}`;
}

export interface Phase { phase: string; label: string; steps: number; status: string; reason: string | null }

/** The reason a step cannot go on, in plain words. "missing: x" is a wait for a person, not a failure. */
export function blockerReason(blocker: string | null): string | null {
  if (blocker === null) return null;
  return blocker.startsWith("missing: ") ? `Waiting for ${blocker.slice(9)}` : blocker;
}

const RANK = ["blocked", "failed", "stale", "waiting", "partial", "running", "done"]; // the worst status shows for a phase

export function phases(s: TrackerState): Phase[] {
  const byPhase = new Map<string, StepView[]>();
  for (const st of stepList(s)) byPhase.set(st.phase, [...(byPhase.get(st.phase) ?? []), st]);
  return [...byPhase].map(([phase, group]) => {
    const worst = [...group].sort((a, b) => RANK.indexOf(a.status) - RANK.indexOf(b.status))[0];
    const blocked = group.find((x) => x.blocker !== null);
    return { phase, label: humanizeKind(phase), steps: group.filter((x) => x.skill !== null).length, status: worst.status, reason: blockerReason(blocked?.blocker ?? null) };
  });
}

/**
 * Offer the recheck button while the newest version of any output is stale, or is blocked by a
 * change (a change keeps the skill on the step it blocks; a run that ends blocked has none).
 * An output a recheck replaced is current again, so the button goes away.
 */
export function needsRecheck(s: TrackerState): boolean {
  return outputs(s).some((g) => g.latest.mark === "stale" || (g.latest.mark === "blocked" && s.steps[g.latest.stepId]?.skill != null));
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
