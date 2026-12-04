"use client";
import { useState } from "react";
import { badgeClass, cardClass, chipClass, headingClass, mutedClass, Tip } from "./primitives";
import { groupFindings, isUnverified, sourceAction, sourceTip, statItems, UNVERIFIED_LABEL, type Finding, type FindingKind, type Report, type ReportSource, type SourceAction } from "./model";

interface Actions { disabled: boolean; onSend: (prompt: string) => void; onSource: (action: SourceAction, source: ReportSource) => void }

function SourceChip({ source, onSource }: { source: ReportSource; onSource: Actions["onSource"] }) {
  const tip = sourceTip(source);
  return (
    <Tip trigger={(describedBy) => (
      <button type="button" aria-describedby={describedBy} className={chipClass} onClick={() => onSource(sourceAction(source), source)}>
        {source.label}{source.excerpt === null && <span className="ml-1 text-slate-500">(no excerpt)</span>}
      </button>
    )}>
      <span className="block font-medium">{tip.title}</span>
      <span className={`block ${tip.hasExcerpt ? "" : "italic text-slate-600"}`}>{tip.excerpt}</span>
      {tip.lines.map((l) => <span key={l} className="block break-all text-slate-600">{l}</span>)}
    </Tip>
  );
}

function FindingRow({ f, onSource }: { f: Finding; onSource: Actions["onSource"] }) {
  return (
    <li className="space-y-1">
      <p className="text-sm text-slate-900">{f.text}{isUnverified(f) && <span className="ml-2 text-xs italic text-slate-600">{UNVERIFIED_LABEL}</span>}</p>
      {f.sources.length > 0 && <ul aria-label="Sources" className="flex flex-wrap gap-1">{f.sources.map((s, i) => <li key={`${s.id}-${i}`}><SourceChip source={s} onSource={onSource} /></li>)}</ul>}
    </li>
  );
}

/** A run's report: overview, stats, findings grouped by kind with excerpt tooltips, caveats and follow-up questions. */
export function ReportCard({ report, disabled, onSend, onSource }: { report: Report } & Actions) {
  const [all, setAll] = useState<ReadonlySet<FindingKind>>(new Set());
  return (
    <section aria-label="Run report" className={`${cardClass} space-y-4`}>
      <header className="flex flex-wrap items-center gap-2">
        <h3 className={headingClass}>{report.title}</h3>
        <span className={badgeClass}>{report.agent}</span>
      </header>
      <p className="text-sm text-slate-800">{report.overview}</p>
      <dl aria-label="Run stats" className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        {statItems(report.stats).map((s) => (
          <div key={s.key} className="rounded-md border border-slate-200 px-2 py-1"><dt className={mutedClass}>{s.label}</dt><dd className="text-sm font-semibold text-slate-900">{s.value}</dd></div>
        ))}
      </dl>
      {groupFindings(report.findings, all).map((g) => (
        <section key={g.kind} aria-label={g.info.label} className="space-y-2">
          <h4 className="flex items-center gap-2">
            <Tip trigger={(describedBy) => <button type="button" aria-describedby={describedBy} className={badgeClass}>{g.info.label}</button>}>{g.info.tip}</Tip>
            <span className={mutedClass}>{report.findings.filter((f) => f.kind === g.kind).length}</span>
          </h4>
          <ul className="space-y-2">{g.shown.map((f) => <FindingRow key={f.id} f={f} onSource={onSource} />)}</ul>
          {g.hidden > 0 && <button type="button" className={chipClass} onClick={() => setAll(new Set([...all, g.kind]))}>Show {g.hidden} more</button>}
        </section>
      ))}
      {report.caveats.length > 0 && <ul aria-label="Caveats" className="list-disc space-y-0.5 pl-5 text-xs text-slate-700">{report.caveats.map((c) => <li key={c}>{c}</li>)}</ul>}
      {report.follow_ups.length > 0 && (
        <div className="space-y-1">
          <h4 className={mutedClass}>Ask next</h4>
          <ul aria-label="Follow-ups" className="flex flex-wrap gap-1.5">
            {report.follow_ups.map((f) => <li key={f.label}><button type="button" className={chipClass} disabled={disabled} title={f.prompt} onClick={() => onSend(f.prompt)}>{f.label}</button></li>)}
          </ul>
        </div>
      )}
    </section>
  );
}

export type { SourceAction };
