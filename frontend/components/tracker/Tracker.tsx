"use client";
import { useEffect, useState } from "react";
import type { ArtifactTarget } from "../artifacts/open";
import { ActivityTab } from "./ActivityTab";
import type { TrackerController } from "./controller";
import { allClaims, emptyTracker, type TrackerState } from "./model";
import { OutputsTab } from "./OutputsTab";
import { PlanTab } from "./PlanTab";
import { RecheckButton } from "./RecheckButton";
import { needsRecheck } from "./views";
import { whyView, type WhyPick } from "./why";

export type InspectorTab = "plan" | "outputs" | "activity";
const TABS: { id: InspectorTab; label: string }[] = [{ id: "plan", label: "Plan" }, { id: "outputs", label: "Outputs" }, { id: "activity", label: "Activity" }];
const PANEL = "";
const H2 = "mb-2 text-[13px] font-medium text-ink-3";

export interface TrackerViewProps {
  state: TrackerState;
  tab: InspectorTab;
  focusId: string | null;
  pick: WhyPick | null; // a recommendation or source chip the person clicked
  className?: string;
  running: boolean;
  onTab: (t: InspectorTab) => void;
  onClaim: (id: string | null) => void;
  onRecheck: () => void;
  onArtifact: (t: ArtifactTarget) => void;
}

export function TrackerView({ state, tab, focusId, pick, className = "", running, onTab, onClaim, onRecheck, onArtifact }: TrackerViewProps) {
  const why = whyView(state, pick);
  const claims = allClaims(state);
  const recheck = needsRecheck(state) && (tab === "plan" || tab === "outputs");
  return (
    <aside aria-label="Tracker" className={`flex min-h-0 min-w-0 flex-col gap-4 overflow-y-auto p-4 lg:border-l lg:border-line ${className}`}>
      {state.error && <p role="alert" className="rounded-xl bg-bad-soft px-3 py-2 text-sm text-bad">{state.error}</p>}
      {state.recovery && (
        <p role="status" className="rounded-xl bg-warn-soft px-3 py-2 text-sm text-warn">
          {state.recovery.running ? "Recovering after restart" : `Recovered: resumed ${state.recovery.resumed.length}, settled ${state.recovery.settled.length}`}
        </p>
      )}
      <section aria-label="Inspector" className={PANEL}>
        <div role="tablist" aria-label="Inspector tabs" className="mb-3 flex gap-1 border-b border-line">
          {TABS.map((t) => (
            <button key={t.id} role="tab" type="button" aria-selected={tab === t.id} onClick={() => onTab(t.id)}
              className={`-mb-px border-b-2 px-3 py-1.5 text-sm font-medium focus:outline-none focus-visible:ring-2 focus-visible:ring-accent ${tab === t.id ? "border-ink text-ink" : "border-transparent text-ink-3 hover:text-ink"}`}>
              {t.label}
            </button>
          ))}
        </div>
        <div role="tabpanel" className="space-y-3">
          {recheck && <RecheckButton running={running} onRecheck={onRecheck} />}
          {tab === "plan" && <PlanTab state={state} />}
          {tab === "outputs" && <OutputsTab state={state} focusId={focusId} onArtifact={onArtifact} />}
          {tab === "activity" && <ActivityTab state={state} />}
        </div>
      </section>
      {(claims.length > 0 || pick !== null || state.openClaim !== null) && <section aria-label="Why" className="border-t border-line pt-4">
        <h2 className={H2}>Why this</h2>
        <ul className="space-y-1 text-sm">{claims.map(({ ref, claim }) => <li key={`${ref}/${claim.id}`}><button type="button" className="text-left underline decoration-line-strong hover:decoration-ink" onClick={() => onClaim(claim.id)}>{claim.text}</button></li>)}</ul>
        {why.kind === "hint" ? <p className="mt-2 text-sm text-ink-3">{why.text}</p> : (
          <div className="mt-2 space-y-2">
            <h3 className="text-xs font-medium text-ink-2">{why.title}</h3>
            {why.entries.map((e, i) => (
              <blockquote key={`${i}-${e.heading}`} className="rounded-md border-l-4 border-line-strong bg-surface p-2 text-sm">
                <p className="font-medium text-ink">{e.heading}</p>
                <p className="mt-1 text-ink-2">{e.excerpt ? <>&ldquo;{e.excerpt.text}&rdquo; <span className="text-xs text-ink-3">(source {e.excerpt.sourceId})</span></> : e.missing}</p>
              </blockquote>
            ))}
            {(pick !== null || state.openClaim !== null) && <button type="button" className="text-xs font-medium text-ink-2 underline hover:text-ink" onClick={() => onClaim(null)}>Close</button>}
          </div>
        )}
      </section>}
    </aside>
  );
}

/** The tracker state of the run being watched, kept in step with the controller. */
export function useTrackerState(controller: TrackerController, runId: string | null): TrackerState {
  const [state, setState] = useState<TrackerState>(emptyTracker);
  useEffect(() => {
    const off = controller.subscribe(setState);
    if (runId !== null) void controller.start(runId);
    return () => { off(); controller.stop(); };
  }, [controller, runId]);
  return state;
}
