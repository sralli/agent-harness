import { StatusMark } from "../ui";
import { formatDuration, type StepRow } from "../tracker/views";

const callTone = (outcome: string) => (outcome === "ok" ? "text-slate-600" : "text-red-700");

/** One row per step: verb, status, duration, and the step's tool calls grouped with counts. */
export function StepList({ rows }: { rows: StepRow[] }) {
  return (
    <ol aria-label="Steps" className="divide-y divide-slate-100">
      {rows.map((r) => (
        <li key={r.id} data-status={r.status} className="space-y-1 py-2 text-sm">
          <div className="flex items-center gap-2">
            <StatusMark status={r.status} />
            <span className="font-medium text-slate-900">{r.label}</span>
            <span className="ml-auto text-xs tabular-nums text-slate-500">{formatDuration(r.durationMs)}</span>
          </div>
          {r.blocker && <p className="pl-6 text-xs text-slate-600">{r.blocker}</p>}
          {r.groups.length > 0 && (
            <p className="flex flex-wrap gap-x-3 gap-y-0.5 pl-6 font-mono text-xs text-slate-600">
              {r.groups.map((g) => <span key={g.tool}>{g.tool} &times;{g.count}</span>)}
            </p>
          )}
          {r.problems.map((c) => (
            <p key={c.callId} className={`pl-6 font-mono text-xs ${callTone(c.outcome)}`}>
              {c.tool} {c.outcome}{c.argsSummary && <span className="text-slate-500"> {c.argsSummary}</span>}
            </p>
          ))}
        </li>
      ))}
    </ol>
  );
}
