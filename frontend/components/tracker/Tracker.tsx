"use client";
import { useEffect, useState } from "react";
import { Chip } from "../ui";
import { TrackerController } from "./controller";
import {
  activity, allClaims, compareVersions, emptyTracker, outputs, refKey, stepList, whyFor,
  type OutputGroup, type TrackerState,
} from "./model";

const GROUPS = ["table", "matrix", "form", "packet"];
// Readable labels for the kinds the skills save; a kind with no entry is shown as it came.
const KIND_LABELS: Record<string, string> = {
  "research-scope": "Research scope", "competitor-leads": "Competitor leads", "company-list": "Companies",
  "page-check": "Page checks", "voice-of-customer": "Customer voice", "typed-findings": "Findings",
  "competitor-matrix": "Competitor matrix", "partial-result-report": "Partial result report",
  "gap-questions": "Gap questions", "prior-art-families": "Prior-art families", "feature-matrix": "Claim chart",
  recommendations: "Recommendation", selection: "Selection", "field-validation": "Field checks",
  counsel_packet: "Counsel packet", "handoff-request": "Handoff request",
  table: "Tables", matrix: "Claim charts", form: "Forms", packet: "Packets",
};
const kindLabel = (k: string) => (k.startsWith("invention-record-") ? `Invention record ${k.slice("invention-record-".length).toUpperCase()}` : (KIND_LABELS[k] ?? k));
const CALL_LIMIT = 20;
const H2 = "mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500";
const PANEL = "rounded-lg border border-slate-200 bg-white p-4 shadow-sm";
const LINK = "text-xs font-medium text-slate-600 underline hover:text-slate-900";

function Output({ g, state }: { g: OutputGroup; state: TrackerState }) {
  const [open, setOpen] = useState(false);
  const prev = g.older[0];
  const diff = prev ? compareVersions(state, g.id, prev.version, g.latest.version) : null;
  return (
    <li className="space-y-1 rounded-md border border-slate-100 px-3 py-2 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-medium text-slate-900">{g.latest.title ?? g.id}</span>
        <span className="text-xs text-slate-500">v{g.latest.version}</span>
        <Chip status={g.latest.mark} reason={g.latest.reason} />
        {prev && <button type="button" className={LINK} onClick={() => setOpen(!open)}>Compare v{prev.version} with v{g.latest.version}</button>}
      </div>
      {g.latest.reason && <p className="text-xs text-slate-600">{g.latest.reason}</p>}
      {open && (diff === null ? <p className="text-xs">Unknown: this version&apos;s content was not sent.</p> : (
        <ul aria-label="Changes" className="list-disc pl-5 text-xs">{diff.length === 0 ? <li>No change</li> : diff.map((c) => <li key={c.field}>{c.field}: {c.before ?? "absent"} to {c.after ?? "absent"}</li>)}</ul>
      ))}
    </li>
  );
}

export function TrackerView({ state, onClaim }: { state: TrackerState; onClaim: (id: string | null) => void }) {
  const act = activity(state);
  const groups = outputs(state);
  const why = state.openClaim ? whyFor(state, state.openClaim) : null;
  const claims = allClaims(state);
  const shown = act.calls.slice(-CALL_LIMIT);
  return (
    <aside aria-label="Tracker" className="flex min-w-0 flex-col gap-4 lg:sticky lg:top-4 lg:max-h-[calc(100vh-2rem)] lg:self-start lg:overflow-y-auto">
      {state.error && <p role="alert" className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800">{state.error}</p>}
      {state.recovery && (
        <p role="status" className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900">
          {state.recovery.running ? "Recovering after restart" : `Recovered: resumed ${state.recovery.resumed.length}, settled ${state.recovery.settled.length}`}
        </p>
      )}
      <section aria-label="Steps" className={PANEL}>
        <h2 className={H2}>Steps</h2>
        <ol className="divide-y divide-slate-100">
          {stepList(state).map((s) => (
            <li key={s.step_id} data-status={s.status} className="space-y-1 py-2 text-sm">
              <div className="flex flex-wrap items-center gap-2">
                <strong className="text-slate-900">{s.phase}</strong>
                {s.skill && <span className="text-slate-600">{s.skill}</span>}
                <Chip status={s.status} reason={s.blocker} />
              </div>
              {s.blocker && <p className="text-xs text-slate-600">{s.blocker}</p>}
              <p className="text-xs text-slate-500">Next: {s.next_action ?? "Unknown"}</p>
              <details className="text-xs text-slate-600">
                <summary className="cursor-pointer select-none">Inputs ({s.input_versions.length})</summary>
                <p className="mt-1 break-all">{s.input_versions.length ? s.input_versions.map(refKey).join(", ") : "none"}</p>
              </details>
            </li>
          ))}
        </ol>
      </section>
      <section aria-label="Outputs" className={PANEL}>
        <h2 className={H2}>Outputs</h2>
        {[...GROUPS, ...new Set(groups.map((g) => g.kind).filter((k) => !GROUPS.includes(k)))].map((kind) => {
          const gs = groups.filter((g) => g.kind === kind);
          return gs.length === 0 ? null : (
            <div key={kind} className="mb-3 last:mb-0">
              <h3 className="mb-1 text-sm font-semibold text-slate-800">{kindLabel(kind)}</h3>
              <ul className="space-y-1.5">{gs.map((g) => <Output key={g.id} g={g} state={state} />)}</ul>
            </div>
          );
        })}
      </section>
      <section aria-label="Activity" className={PANEL}>
        <h2 className={H2}>Activity</h2>
        <p className="text-sm">Model mode: <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-xs">{act.mode ?? "Unknown"}</span>{act.mode === null && <span className="ml-2 text-xs text-slate-500">(the API does not report it yet)</span>}</p>
        <p className="mt-1 text-sm">Execution mode: <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-xs">{act.executionMode ?? "Unknown"}</span></p>
        <p className="mt-1 text-xs text-slate-600">Skill: {act.currentSkill ?? "none"} · Code: {act.currentCodeHash ?? "none"}</p>
        <p className="mt-2 text-xs font-medium text-slate-700">
          {act.calls.length > CALL_LIMIT ? `Last ${CALL_LIMIT} of ${act.calls.length} calls` : `${act.calls.length} calls`}
        </p>
        <ul aria-label="SDK calls" className="mt-1 space-y-0.5 text-xs">
          {shown.map((c) => (
            <li key={c.callId} className="flex items-center gap-2"><span className="font-mono">{c.tool}</span><Chip status={c.done ? "done" : "running"} /></li>
          ))}
        </ul>
        <ul aria-label="Sub-agents" className="mt-2 space-y-0.5 text-xs">{act.lanes.map((l) => <li key={l.subtaskId} className="flex items-center gap-2">{l.label} <Chip status={l.status} /></li>)}</ul>
      </section>
      <section aria-label="Why" className={PANEL}>
        <h2 className={H2}>Why?</h2>
        <ul className="space-y-1 text-sm">{claims.map(({ ref, claim }) => <li key={`${ref}/${claim.id}`}><button type="button" className="text-left underline decoration-slate-300 hover:decoration-slate-700" onClick={() => onClaim(claim.id)}>{claim.text}</button></li>)}</ul>
        {why && (
          <blockquote className="mt-2 rounded-md border-l-4 border-slate-300 bg-slate-50 p-2 text-sm">
            {why.claim.excerpt ? <>{why.claim.excerpt.text} (source {why.claim.excerpt.sourceId})</> : "Unverified: no excerpt was recorded."}
            <button type="button" className={`${LINK} ml-2`} onClick={() => onClaim(null)}>Close</button>
          </blockquote>
        )}
      </section>
    </aside>
  );
}

/** The panel beside the chat. Give it the run being watched and a source for history and live events. */
export function Tracker({ controller, runId }: { controller: TrackerController; runId: string | null }) {
  const [state, setState] = useState<TrackerState>(emptyTracker);
  useEffect(() => {
    const off = controller.subscribe(setState);
    if (runId !== null) void controller.start(runId);
    return () => { off(); controller.stop(); };
  }, [controller, runId]);
  return <TrackerView state={state} onClaim={(id) => controller.openClaim(id)} />;
}
