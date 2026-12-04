"use client";
import { useEffect, useRef } from "react";
import { CopyChip } from "../CopyChip";
import { DocumentView } from "../documents/DocumentView";
import { documentText } from "../documents/model";
import { Chip, btnGhost } from "../ui";
import { renderBody, type ArtifactBody, type FieldRow } from "./render";
import { staleNote, switchableVersions, targetOfInput, versionTarget, type ArtifactDetail, type ArtifactTarget } from "./open";

const STATUS_TEXT: Record<string, string> = { complete: "Complete", missing: "Missing", needs_counsel: "Needs counsel" };
const STATUS_TONE: Record<string, string> = { complete: "done", missing: "failed", needs_counsel: "waiting" };

function Field({ f }: { f: FieldRow }) {
  return (
    <div className="grid gap-0.5 py-1.5 sm:grid-cols-[10rem_1fr] sm:gap-3">
      <dt className="flex items-center gap-2 text-xs font-medium text-ink-2">{f.name}</dt>
      <dd className="min-w-0 whitespace-pre-wrap break-words text-sm text-ink">
        {f.value}
        {f.status && <Chip status={STATUS_TONE[f.status]} label={STATUS_TEXT[f.status]} />}
      </dd>
    </div>
  );
}

export function Body({ body }: { body: ArtifactBody }) {
  if (body.type === "json") return <pre aria-label="Content" className="max-h-[60vh] overflow-auto rounded-md bg-surface p-3 text-xs text-ink">{body.text}</pre>;
  if (body.type === "table") {
    return (
      <div className="overflow-x-auto">
        <table aria-label="Content" className="w-full border-collapse text-left text-sm">
          <thead><tr className="border-b border-line text-[13px] text-ink-2">{body.columns.map((c) => <th key={c} className="px-2 py-1.5 font-medium">{c}</th>)}</tr></thead>
          <tbody className="divide-y divide-line">{body.rows.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j} className="px-2 py-1.5 align-top text-ink">{c}</td>)}</tr>)}</tbody>
        </table>
      </div>
    );
  }
  return (
    <div aria-label="Content" className="space-y-3">
      {body.banner && <p className="rounded-md bg-surface px-3 py-2 text-sm text-ink">{body.banner}</p>}
      {body.sections.map((s, i) => (
        <section key={`${i}-${s.title}`} className="space-y-1">
          <h3 className="text-sm font-semibold text-ink">{s.title}</h3>
          {s.note && <p className="text-xs text-ink-2">{s.note}</p>}
          <dl className="divide-y divide-line">{s.fields.map((f) => <Field key={f.name} f={f} />)}</dl>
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
    <div className="fixed inset-0 z-40 flex justify-end bg-ink/20" onClick={onClose}>
      <aside role="dialog" aria-modal="true" aria-label={detail ? `${detail.name} version ${detail.version}` : "Artifact"} onClick={(e) => e.stopPropagation()}
        className="flex h-full w-full flex-col gap-3 overflow-y-auto bg-canvas p-5 shadow-float sm:max-w-xl sm:data-[doc=true]:max-w-3xl" data-doc={detail?.kind === "document"}>
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0 space-y-1">
            <h2 className="text-base font-medium text-ink">{detail?.name ?? "Artifact"}</h2>
            {detail && (
              <div className="flex flex-wrap items-center gap-2 text-xs text-ink-2">
                <span>Version {detail.version}</span>
                <Chip status={detail.status === "current" ? "fresh" : detail.status} label={detail.status} reason={detail.stale_reason} />
                <CopyChip value={detail.artifact_id} />
              </div>
            )}
          </div>
          <button ref={closeRef} type="button" className={btnGhost} onClick={onClose}>Close</button>
        </div>
        {loading && <p className="text-sm text-ink-3">Loading</p>}
        {error && <p role="alert" className="rounded-xl bg-bad-soft px-3 py-2 text-sm text-bad">{error}</p>}
        {detail && (
          <>
            {staleNote(detail) && <p className="rounded-xl bg-warn-soft px-3 py-2 text-sm text-warn">{staleNote(detail)}</p>}
            {versions.length > 0 && (
              <div role="group" aria-label="Versions" className="flex flex-wrap items-center gap-1.5">
                <span className="text-xs text-ink-3">Version</span>
                {versions.map((v) => (
                  <button key={v} type="button" aria-pressed={v === detail.version} onClick={() => onOpen(versionTarget(detail, v))}
                    className={`rounded-full px-2.5 py-0.5 text-[13px] font-medium ${v === detail.version ? "bg-ink text-white" : "bg-surface text-ink hover:bg-pressed"}`}>v{v}</button>
                ))}
              </div>
            )}
            {detail.made_from.length > 0 && (
              <section aria-label="Made from" className="space-y-1">
                <h3 className="text-[13px] font-medium text-ink-3">Made from</h3>
                <ul className="flex flex-wrap gap-1.5">
                  {detail.made_from.map((m) => <li key={`${m.id}@${m.version}`}><button type="button" onClick={() => onOpen(targetOfInput(m))} className="rounded-full bg-surface px-2.5 py-0.5 text-[13px] font-medium text-ink hover:bg-pressed">{m.name} <span className="text-ink-3">v{m.version}</span></button></li>)}
                </ul>
              </section>
            )}
            {detail.detail && <p className="text-sm text-ink-2">{detail.detail}</p>}
            {detail.kind === "document" && documentText(detail.content) !== null
              ? <DocumentView markdown={documentText(detail.content) ?? ""} onOpenDocument={(id, version) => onOpen({ id, version })} />
              : <Body body={renderBody(detail.kind, detail.content)} />}
          </>
        )}
      </aside>
    </div>
  );
}
