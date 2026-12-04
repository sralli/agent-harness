import type { SavedInfo } from "../tracker/model";
import { StatusMark } from "../ui";
import { formatDuration, type StepRow } from "../tracker/views";
import { freshByStep, phrases, problemText } from "./traceWords";

/** One row per step: its verb, how long it took, and what its tool calls did in plain words. Exceptions show in colour. */
export function StepList({ rows, saved = {} }: { rows: StepRow[]; saved?: Record<string, SavedInfo> }) {
  const fresh = freshByStep(rows);
  return (
    <ol aria-label="Steps" className="space-y-3">
      {rows.map((r) => {
        const calls = fresh.get(r.id) ?? [];
        return (
        <li key={r.id} data-status={r.status} className="space-y-0.5 text-[13px] leading-5">
          <div className="flex items-center gap-2">
            <StatusMark status={r.status} />
            <span className="font-medium text-ink">{r.label}</span>
            <span className="ml-auto tabular-nums text-ink-3">{r.durationMs !== null && r.durationMs >= 100 ? formatDuration(r.durationMs) : ""}</span>
          </div>
          {r.blocker && <p className="pl-6 text-ink-2">{r.blocker}</p>}
          {phrases(calls, saved).length > 0 && <p className="pl-6 text-ink-2">{phrases(calls, saved).join(", ")}</p>}
          {calls.filter((c) => c.outcome !== "ok").map((c) => (
            <p key={c.callId} className={c.outcome === "denied" ? "pl-6 text-ink-2" : "pl-6 text-bad"}>{problemText(c)}{c.argsSummary && <span className="text-ink-3"> ({c.argsSummary})</span>}</p>
          ))}
        </li>
        );
      })}
    </ol>
  );
}
