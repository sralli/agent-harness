"use client";
import { useEffect, useState } from "react";
import { TrackerController } from "./controller";
import {
  activity, allClaims, compareVersions, emptyTracker, outputs, refKey, stepList, whyFor,
  type OutputGroup, type TrackerState,
} from "./model";

const GROUPS = ["table", "matrix", "form", "packet"];

function Mark({ mark, reason }: { mark: string; reason: string | null }) {
  return <span data-mark={mark} title={reason ?? undefined}>[{mark}{reason ? `: ${reason}` : ""}]</span>;
}

function Output({ g, state }: { g: OutputGroup; state: TrackerState }) {
  const [open, setOpen] = useState(false);
  const prev = g.older[0];
  const diff = prev ? compareVersions(state, g.id, prev.version, g.latest.version) : null;
  return (
    <li>
      {g.latest.title ?? g.id} v{g.latest.version} <Mark mark={g.latest.mark} reason={g.latest.reason} />
      {prev && <button type="button" onClick={() => setOpen(!open)}>Compare v{prev.version} with v{g.latest.version}</button>}
      {open && (diff === null ? <p>Unknown: this version&apos;s content was not sent.</p> : (
        <ul aria-label="Changes">{diff.length === 0 ? <li>No change</li> : diff.map((c) => <li key={c.field}>{c.field}: {c.before ?? "absent"} to {c.after ?? "absent"}</li>)}</ul>
      ))}
    </li>
  );
}

export function TrackerView({ state, onClaim }: { state: TrackerState; onClaim: (id: string | null) => void }) {
  const act = activity(state);
  const groups = outputs(state);
  const why = state.openClaim ? whyFor(state, state.openClaim) : null;
  return (
    <aside aria-label="Tracker">
      {state.recovery && (
        <p role="status">
          {state.recovery.running ? "Recovering after restart" : `Recovered: resumed ${state.recovery.resumed.length}, settled ${state.recovery.settled.length}`}
        </p>
      )}
      <section aria-label="Steps">
        <h2>Steps</h2>
        <ol>
          {stepList(state).map((s) => (
            <li key={s.step_id} data-status={s.status}>
              <strong>{s.phase}</strong> {s.skill ?? ""} <Mark mark={s.status} reason={s.blocker} />
              <div>Inputs: {s.input_versions.length ? s.input_versions.map(refKey).join(", ") : "none"}</div>
              <div>Next: {s.next_action ?? "Unknown"}</div>
            </li>
          ))}
        </ol>
      </section>
      <section aria-label="Outputs">
        <h2>Outputs</h2>
        {[...GROUPS, ...new Set(groups.map((g) => g.kind).filter((k) => !GROUPS.includes(k)))].map((kind) => {
          const gs = groups.filter((g) => g.kind === kind);
          return gs.length === 0 ? null : (
            <div key={kind}><h3>{kind}</h3><ul>{gs.map((g) => <Output key={g.id} g={g} state={state} />)}</ul></div>
          );
        })}
      </section>
      <section aria-label="Activity">
        <h2>Activity</h2>
        <p>Model mode: {act.mode ?? "Unknown"}</p>
        <p>Skill: {act.currentSkill ?? "none"} Code: {act.currentCodeHash ?? "none"}</p>
        <ul aria-label="SDK calls">{act.calls.map((c) => <li key={c.callId}>{c.tool} {c.done ? "done" : "running"}</li>)}</ul>
        <ul aria-label="Sub-agents">{act.lanes.map((l) => <li key={l.subtaskId}>{l.label}: {l.status}</li>)}</ul>
      </section>
      <section aria-label="Why">
        <h2>Why?</h2>
        <ul>{allClaims(state).map(({ ref, claim }) => <li key={`${ref}/${claim.id}`}><button type="button" onClick={() => onClaim(claim.id)}>{claim.text}</button></li>)}</ul>
        {why && (
          <blockquote>
            {why.claim.excerpt ? <>{why.claim.excerpt.text} (source {why.claim.excerpt.sourceId})</> : "Unverified: no excerpt was recorded."}
            <button type="button" onClick={() => onClaim(null)}>Close</button>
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
  return (
    <>
      {controller.error && <p role="alert">{controller.error}</p>}
      <TrackerView state={state} onClaim={(id) => controller.openClaim(id)} />
    </>
  );
}
