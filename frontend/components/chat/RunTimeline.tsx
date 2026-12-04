"use client";
import { useState } from "react";
import type { TrackerState } from "../tracker/model";
import { stepRows, summaryLine, turnSummary } from "../tracker/views";
import { StepList } from "./StepList";

/** "Worked for 9 s ..." block: open while the run works, closed when it ends, and the person can toggle it. */
export function RunTimeline({ tracker, running }: { tracker: TrackerState; running: boolean }) {
  const [chosen, setChosen] = useState<boolean | null>(null);
  const open = chosen ?? running;
  const rows = stepRows(tracker);
  if (rows.length === 0 && !running) return null;
  return (
    <details open={open} onToggle={(e) => { const next = e.currentTarget.open; if (next !== open) setChosen(next); }} className="rounded-lg border border-slate-200 bg-white text-sm shadow-sm">
      <summary className="cursor-pointer select-none px-3 py-2 text-slate-700">
        {summaryLine(turnSummary(tracker))}
        <span className="ml-2 text-xs text-slate-500">{running ? "working" : "done"}</span>
      </summary>
      <div className="border-t border-slate-100 px-3"><StepList rows={rows} /></div>
    </details>
  );
}
