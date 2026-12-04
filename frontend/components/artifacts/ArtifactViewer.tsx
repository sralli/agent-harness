"use client";
import { useEffect, useRef } from "react";
import { CopyChip } from "../CopyChip";
import { Chip, btnGhost } from "../ui";
import { renderBody, type ArtifactBody, type FieldRow } from "./render";
import { staleNote, switchableVersions, targetOfInput, versionTarget, type ArtifactDetail, type ArtifactTarget } from "./open";

const STATUS_TEXT: Record<string, string> = { complete: "Complete", missing: "Missing", needs_counsel: "Needs counsel" };
const STATUS_TONE: Record<string, string> = { complete: "done", missing: "failed", needs_counsel: "waiting" };

function Field({ f }: { f: FieldRow }) {
  return (
    <div className="grid gap-0.5 py-1.5 sm:grid-cols-[10rem_1fr] sm:gap-3">
      <dt className="flex items-center gap-2 text-xs font-medium text-slate-600">{f.name}</dt>
      <dd className="min-w-0 whitespace-pre-wrap break-words text-sm text-slate-900">
        {f.value}
        {f.status && <Chip status={STATUS_TONE[f.status]} label={STATUS_TEXT[f.status]} />}
      </dd>
    </div>
  );
}

export function Body({ body }: { body: ArtifactBody }) {
  if (body.type === "json") return <pre aria-label="Content" className="max-h-[60vh] overflow-auto rounded-md bg-slate-50 p-3 text-xs text-slate-800">{body.text}</pre>;
  if (body.type === "table") {
    return (
      <div className="overflow-x-auto">
        <table aria-label="Content" className="w-full border-collapse text-left text-sm">
          <thead><tr className="border-b border-slate-200 text-xs uppercase tracking-wide text-slate-600">{body.columns.map((c) => <th key={c} className="px-2 py-1.5 font-medium">{c}</th>)}</tr></thead>
          <tbody className="divide-y divide-slate-100">{body.rows.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j} className="px-2 py-1.5 align-top text-slate-800">{c}</td>)}</tr>)}</tbody>
        </table>
      </div>
    );
  }
  return (
    <div aria-label="Content" className="space-y-3">
      {body.banner && <p className="rounded-md bg-slate-100 px-3 py-2 text-sm text-slate-800">{body.banner}</p>}
      {body.sections.map((s, i) => (
        <section key={`${i}-${s.title}`} className="space-y-1">
          <h3 className="text-sm font-semibold text-slate-900">{s.title}</h3>
          {s.note && <p className="text-xs text-slate-600">{s.note}</p>}
          <dl className="divide-y divide-slate-100">{s.fields.map((f) => <Field key={f.name} f={f} />)}</dl>
        </section>
      ))}
    </div>
  );
}

/** A side sheet (full height, full width on a narrow screen) with one artifact version. Escape and the Close button shut it. */
export function ArtifactViewer({ detail, error, loading, onClose, onOpen }: { detail: ArtifactDetail | null; error: string | null; loading: boolean; onClose: () => void; onOpen: (t: ArtifactTarget) => void }) {
  const closeRef = useRef<HTMLButtonElement>(null);
  useEffect(() => { // focus moves into the panel and goes back to what opened it
    const before = document.activeElement as HTMLElement | null;
    closeRef.current?.focus();
    return () => before?.focus?.();
  }, []);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose]);
  const versions = detail ? switchableVersions(detail) : [];
  return (
    <div className="fixed inset-0 z-40 flex justify-end bg-slate-900/30" onClick={onClose}>
      <aside role="dialog" aria-modal="true" aria-label={detail ? `${detail.name} version ${detail.version}` : "Artifact"} onClick={(e) => e.stopPropagation()}
        className="flex h-full w-full flex-col gap-3 overflow-y-auto bg-white p-4 shadow-xl sm:max-w-xl">
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0 space-y-1">
            <h2 className="text-base font-semibold text-slate-900">{detail?.name ?? "Artifact"}</h2>
            {detail && (
              <div className="flex flex-wrap items-center gap-2 text-xs text-slate-600">
                <span>Version {detail.version}</span>
                <Chip status={detail.status === "current" ? "fresh" : detail.status} label={detail.status} reason={detail.stale_reason} />
                <CopyChip value={detail.artifact_id} />
              </div>
            )}
          </div>
          <button ref={closeRef} type="button" className={btnGhost} onClick={onClose}>Close</button>
        </div>
        {loading && <p className="text-sm text-slate-500">Loading</p>}
        {error && <p role="alert" className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800">{error}</p>}
        {detail && (
          <>
            {staleNote(detail) && <p className="rounded-md bg-orange-50 px-3 py-2 text-sm text-orange-900">{staleNote(detail)}</p>}
            {versions.length > 0 && (
              <div role="group" aria-label="Versions" className="flex flex-wrap items-center gap-1.5">
                <span className="text-xs text-slate-500">Version</span>
                {versions.map((v) => (
                  <button key={v} type="button" aria-pressed={v === detail.version} onClick={() => onOpen(versionTarget(detail, v))}
                    className={`rounded-md border px-2 py-0.5 text-xs font-medium ${v === detail.version ? "border-slate-900 bg-slate-900 text-white" : "border-slate-300 bg-white text-slate-800 hover:bg-slate-50"}`}>v{v}</button>
                ))}
              </div>
            )}
            {detail.made_from.length > 0 && (
              <section aria-label="Made from" className="space-y-1">
                <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500">Made from</h3>
                <ul className="flex flex-wrap gap-1.5">
                  {detail.made_from.map((m) => <li key={`${m.id}@${m.version}`}><button type="button" onClick={() => onOpen(targetOfInput(m))} className="rounded-full border border-slate-300 bg-slate-50 px-2.5 py-0.5 text-xs text-slate-800 hover:bg-slate-100">{m.name} <span className="text-slate-500">v{m.version}</span></button></li>)}
                </ul>
              </section>
            )}
            {detail.detail && <p className="text-sm text-slate-700">{detail.detail}</p>}
            <Body body={renderBody(detail.kind, detail.content)} />
          </>
        )}
      </aside>
    </div>
  );
}
