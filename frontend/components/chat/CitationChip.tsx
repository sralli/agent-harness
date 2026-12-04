"use client";
import { Tip } from "../report/primitives";
import { KINDS_INFO, sourceAction, type CitedFinding, type ReportSource, type SourceAction } from "../report/model";

/** A small numbered badge after a claim. It is always a focusable button: focus or hover opens its card, and a click opens the source it came from (a finding with no source has only the card). */
export function CitationChip({ cite, onSource }: { cite: CitedFinding; onSource: (a: SourceAction, s: ReportSource) => void }) {
  const { finding, source } = cite;
  return (
    <Tip card inline trigger={(describedBy, open) => (
      <button
        type="button" aria-describedby={describedBy} aria-label={`Source ${cite.n}`}
        onClick={() => { if (source !== null) onSource(sourceAction(source), source); }}
        className={`mx-0.5 inline-flex h-[18px] min-w-[18px] translate-y-[-1px] items-center justify-center rounded-full px-1 align-middle text-[11px] font-medium tabular-nums leading-none focus:outline-none focus-visible:ring-2 focus-visible:ring-accent ${open ? "bg-accent text-white" : "bg-pressed text-ink-2 hover:bg-line-strong"}`}
      >{cite.n}</button>
    )}>
      <span className="block text-xs text-ink-3">{KINDS_INFO[finding.kind].label}</span>
      <span className="mt-0.5 block font-medium">{finding.text}</span>
      {cite.shown.map((src, i) => (
        <span key={`${src.id}-${i}`} className="mt-2 block border-t border-line pt-2">
          <span className="block text-xs text-ink-3">{src.label}{src.date ? `, ${src.date}` : ""}</span>
          <span className={`mt-0.5 block ${src.excerpt === null ? "italic text-ink-2" : ""}`}>{src.excerpt ?? "No excerpt was recorded for this source."}</span>
        </span>
      ))}
    </Tip>
  );
}
