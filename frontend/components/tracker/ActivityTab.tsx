import { Chip } from "../ui";
import type { TrackerState } from "./model";
import { activity } from "./model";
import { compactionLine, stepRows } from "./views";

/** Every call grouped by the step that made it, plus the model and execution mode. */
export function ActivityTab({ state }: { state: TrackerState }) {
  const act = activity(state);
  const rows = stepRows(state).filter((r) => r.callCount > 0 || r.codeLabel !== null);
  const unplaced = state.calls.filter((c) => c.stepId === null);
  return (
    <div className="space-y-3 text-sm">
      <p>Model mode: <span className="rounded bg-surface px-1.5 py-0.5 font-mono text-xs">{act.mode ?? "Unknown"}</span></p>
      <p>Execution mode: <span className="rounded bg-surface px-1.5 py-0.5 font-mono text-xs">{act.executionMode ?? "Unknown"}</span></p>
      <p className="text-xs text-ink-2">Skill: {act.currentSkill ?? "none"} &middot; Code: {act.currentCodeHash ?? "none"} &middot; {state.calls.length} calls</p>
      <ul aria-label="Calls by step" className="space-y-2">
        {rows.map((r) => (
          <li key={r.id}>
            <p className="text-xs font-semibold text-ink">{r.label} <span className="font-normal text-ink-3">{r.callCount} calls</span>{r.codeLabel !== null && <span className={`ml-2 font-normal ${r.codeLabel.startsWith("fallback") ? "text-bad" : "text-ink-3"}`}>{r.codeLabel}</span>}</p>
            <p className="flex flex-wrap gap-x-3 font-mono text-xs text-ink-2">{r.groups.map((g) => <span key={g.tool}>{g.tool} &times;{g.count}</span>)}</p>
            {r.problems.map((c) => <p key={c.callId} className="font-mono text-xs text-bad">{c.tool} {c.outcome} {c.argsSummary}</p>)}
          </li>
        ))}
      </ul>
      {state.compactions.length > 0 && (
        <ul aria-label="Context" className="space-y-0.5 text-xs text-ink-2">
          {state.compactions.map((c, i) => <li key={i}>{compactionLine(c)}</li>)}
        </ul>
      )}
      {unplaced.length > 0 && <p className="text-xs text-ink-3">{unplaced.length} calls were not tied to a step.</p>}
      <ul aria-label="Sub-agents" className="space-y-0.5 text-xs">{act.lanes.map((l) => <li key={l.subtaskId} className="flex items-center gap-2">{l.label} <Chip status={l.status} /></li>)}</ul>
    </div>
  );
}
