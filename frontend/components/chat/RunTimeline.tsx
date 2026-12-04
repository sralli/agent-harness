"use client";
import { useEffect, useRef, useState } from "react";
import type { TrackerState } from "../tracker/model";
import { stepRows } from "../tracker/views";
import { humanizeKind } from "../tracker/model";
import { ChevronRight } from "../icons";
import { StepList } from "./StepList";
import { currentLabel, pastSummary } from "./traceWords";

const HOLD_MS = 1000; // each step label stays at least this long, so a fast run does not flicker

/** The label to show: a new one waits until the old one has held for HOLD_MS. */
function useHeldLabel(label: string): string {
  const [shown, setShown] = useState(label);
  const since = useRef(0); // when `shown` went up; 0 until the first effect
  useEffect(() => {
    if (since.current === 0) since.current = Date.now();
    if (label === shown) return;
    const wait = Math.max(0, HOLD_MS - (Date.now() - since.current));
    const id = window.setTimeout(() => { since.current = Date.now(); setShown(label); }, wait);
    return () => window.clearTimeout(id);
  }, [label, shown]);
  return shown;
}

/**
 * What the run did, folded into one line. While the run works and no answer has started it names the
 * step in the present tense with a shimmer; once the answer's first words arrive it latches shut and
 * reads as counts in the past tense. The person can open it; their choice wins.
 */
export function RunTimeline({ tracker, running, answering, stopped, agentLine }: { tracker: TrackerState; running: boolean; answering: boolean; stopped: boolean; agentLine: string | null }) {
  const [chosen, setChosen] = useState<boolean | null>(null);
  const working = running && !answering;
  const rows = stepRows(tracker);
  const label = useHeldLabel(currentLabel(tracker) ?? "Working");
  if (rows.length === 0 && !running) return null;
  const open = chosen ?? false;
  const summary = pastSummary(tracker) + (stopped ? " · stopped" : "");
  return (
    <section aria-label="Run trace" className="text-[13px] leading-5">
      <button type="button" aria-expanded={open} onClick={() => setChosen(!open)} className="group flex max-w-full items-center gap-1.5 rounded-chip py-1 text-left text-ink-3 hover:text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent">
        <ChevronRight className={`shrink-0 transition-transform ${open ? "rotate-90" : ""}`} />
        <span className="relative h-5 min-w-0 overflow-hidden">
          {working
            ? <span key={label} className="label-in shimmer block truncate font-medium">{label}</span>
            : <span className="block truncate font-medium">{summary}</span>}
        </span>
      </button>
      {open && (
        <div className="mt-1 space-y-3 border-l border-line pl-4">
          {agentLine && <p className="text-ink-3">{agentLine}</p>}
          <StepList rows={rows} saved={tracker.saved} />
        </div>
      )}
    </section>
  );
}

export const handledBy = (agent: string, reason: string | null): string => `Handled by the ${humanizeKind(agent).toLowerCase()} agent${reason ? ` (${reason})` : ""}`;
