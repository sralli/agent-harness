"use client";
import { useState } from "react";
import { ChevronRight } from "../icons";
import { badgeClass, chipClass, mutedClass, Tip } from "./primitives";
import { groupFindings, isUnverified, sourceAction, sourceTip, statItems, UNVERIFIED_LABEL, type Finding, type FindingKind, type Report, type ReportSource, type SourceAction } from "./model";

interface Actions { onSource: (action: SourceAction, source: ReportSource) => void }

function SourceChip({ source, onSource }: { source: ReportSource; onSource: Actions["onSource"] }) {
  const tip = sourceTip(source);
  return (
    <Tip trigger={(describedBy) => (
      <button type="button" aria-describedby={describedBy} className={chipClass} onClick={() => onSource(sourceAction(source), source)}>
        {source.label}{source.excerpt === null && <span className="ml-1 text-ink-3">(no excerpt)</span>}
      </button>
    )}>
      <span className="block font-medium">{tip.title}</span>
      <span className={`block ${tip.hasExcerpt ? "" : "italic opacity-80"}`}>{tip.excerpt}</span>
      {tip.lines.map((l) => <span key={l} className="block break-all opacity-70">{l}</span>)}
    </Tip>
  );
}

function FindingRow({ f, onSource }: { f: Finding; onSource: Actions["onSource"] }) {
  return (
    <li className="space-y-1.5">
      <p className="text-sm text-ink">{f.text}{isUnverified(f) && <span className="ml-2 text-xs text-warn">{UNVERIFIED_LABEL}</span>}</p>
      {f.sources.length > 0 && <ul aria-label="Sources" className="flex flex-wrap gap-1.5">{f.sources.map((s, i) => <li key={`${s.id}-${i}`}><SourceChip source={s} onSource={onSource} /></li>)}</ul>}
    </li>
  );
}

/**
 * The details of an answer: the findings it rests on grouped by kind, with excerpt tooltips, and the caveats.
 * It folds away under the answer; the overview is the answer itself, so it shows here only when no answer text came.
 */
export function ReportCard({ report, showOverview, onSource }: { report: Report; showOverview: boolean } & Actions) {
  const [all, setAll] = useState<ReadonlySet<FindingKind>>(new Set());
  const [open, setOpen] = useState(false);
  const unverified = report.stats.unverified;
  return (
    <section aria-label="Run report" className="text-[13px] leading-5">
      <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className="flex items-center gap-1.5 rounded-chip py-1 text-ink-3 hover:text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent">
        <ChevronRight className={`shrink-0 transition-transform ${open ? "rotate-90" : ""}`} />
        <span className="font-medium">Details: {report.findings.length} findings{unverified > 0 ? `, ${unverified} unverified` : ""}</span>
      </button>
      {(open || showOverview) && (
        <div className="mt-2 space-y-4 rounded-card border border-line p-4">
          {showOverview && <p className="text-sm text-ink">{report.overview}</p>}
          {open && (
            <>
              <p className={mutedClass}>{statItems(report.stats).map((s) => `${s.value} ${s.label.toLowerCase()}`).join(" · ")}</p>
              {groupFindings(report.findings, all).map((g) => (
                <section key={g.kind} aria-label={g.info.label} className="space-y-2">
                  <h4 className="flex items-center gap-2">
                    <Tip trigger={(describedBy) => <button type="button" aria-describedby={describedBy} className={badgeClass}>{g.info.label}</button>}>{g.info.tip}</Tip>
                    <span className={mutedClass}>{report.findings.filter((f) => f.kind === g.kind).length}</span>
                  </h4>
                  <ul className="space-y-3">{g.shown.map((f) => <FindingRow key={f.id} f={f} onSource={onSource} />)}</ul>
                  {g.hidden > 0 && <button type="button" className={chipClass} onClick={() => setAll(new Set([...all, g.kind]))}>Show {g.hidden} more</button>}
                </section>
              ))}
              {report.caveats.length > 0 && <ul aria-label="Caveats" className="list-disc space-y-0.5 pl-5 text-xs text-ink-2">{report.caveats.map((c) => <li key={c}>{c}</li>)}</ul>}
            </>
          )}
        </div>
      )}
    </section>
  );
}

export type { SourceAction };
