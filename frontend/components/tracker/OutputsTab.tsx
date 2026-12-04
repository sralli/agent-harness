"use client";
import { useEffect, useRef, useState } from "react";
import { targetOfCard, type ArtifactTarget } from "../artifacts/open";
import { Chip } from "../ui";
import { compareVersions, outputs, type OutputGroup, type TrackerState } from "./model";

const LINK = "text-xs font-medium text-ink-2 underline hover:text-ink";

const MADE_FROM_SHOWN = 3;

function madeFromText(refs: { name: string; version: number }[]): string {
  const shown = refs.slice(0, MADE_FROM_SHOWN).map((m) => `${m.name} v${m.version}`).join(", ");
  return refs.length > MADE_FROM_SHOWN ? `${shown} and ${refs.length - MADE_FROM_SHOWN} more` : shown;
}

function Output({ g, state, focused, onArtifact }: { g: OutputGroup; state: TrackerState; focused: boolean; onArtifact: (t: ArtifactTarget) => void }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLLIElement>(null);
  useEffect(() => { if (focused) ref.current?.scrollIntoView?.({ block: "nearest" }); }, [focused]);
  const l = g.latest;
  const prev = g.older[0];
  const diff = prev ? compareVersions(state, g.id, prev.version, l.version) : null;
  return (
    <li ref={ref} data-focused={focused} className={`relative space-y-1 rounded-xl border px-3 py-2.5 text-sm hover:bg-hover ${focused ? "border-ink" : "border-line"}`}>
      <div className="flex flex-wrap items-center gap-2">
        <button type="button" aria-label={`Open ${l.name} version ${l.version}`} onClick={() => onArtifact(targetOfCard(g))} className="font-medium text-ink after:absolute after:inset-0 after:content-['']">{l.name}</button>
        <span className="text-xs text-ink-3">v{l.version}</span>
        {l.mark !== "fresh" && <Chip status={l.mark} label={l.mark} reason={l.reason} />}
        <span aria-hidden className="ml-auto text-xs font-medium text-ink-3">Open &rsaquo;</span>
      </div>
      {l.detail && <p className="text-xs text-ink-2">{l.detail}</p>}
      {l.reason && <p className="text-xs text-ink-2">{l.reason}</p>}
      {l.madeFrom.length > 0 && <p className="text-xs text-ink-3">Made from {madeFromText(l.madeFrom)}</p>}
      <div className="relative z-10 flex flex-wrap items-center gap-2">
        {prev && <button type="button" className={LINK} onClick={() => setOpen(!open)}>Compare v{prev.version} with v{l.version}</button>}
      </div>
      {open && (diff === null ? <p className="text-xs">Unknown: this version&apos;s content was not sent.</p> : (
        <ul aria-label="Changes" className="list-disc pl-5 text-xs">{diff.length === 0 ? <li>No change</li> : diff.map((c) => <li key={c.field}>{c.field}: {c.before ?? "absent"} to {c.after ?? "absent"}</li>)}</ul>
      ))}
    </li>
  );
}

/** Named artifact cards: name, version, current or stale, detail, what it was made from, id chip. */
export function OutputsTab({ state, focusId, onArtifact }: { state: TrackerState; focusId: string | null; onArtifact: (t: ArtifactTarget) => void }) {
  const groups = outputs(state);
  if (groups.length === 0) return <p className="text-sm text-ink-3">Nothing saved yet.</p>;
  return <ul aria-label="Saved outputs" className="space-y-1.5">{groups.map((g) => <Output key={g.id} g={g} state={state} focused={g.id === focusId} onArtifact={onArtifact} />)}</ul>;
}
