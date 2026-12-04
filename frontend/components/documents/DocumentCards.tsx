"use client";
import { Chip, btnGhost } from "../ui";
import { FileText } from "../icons";
import { cardStatus, type DocCard } from "./model";

/** The documents a run wrote, one hairline card each: what it is, its version and status, then Open and Download. */
export function DocumentCards({ docs, staleRefs, onOpen, onDownload }: { docs: DocCard[]; staleRefs: Readonly<Record<string, string>>; onOpen: (d: DocCard) => void; onDownload: (d: DocCard) => void }) {
  if (docs.length === 0) return null;
  return (
    <ul aria-label="Documents" className="grid gap-2">
      {docs.map((d) => {
        const status = cardStatus(d, staleRefs);
        return (
        <li key={d.artifactId} className="flex items-start gap-3 rounded-card border border-line bg-canvas p-3">
          <FileText className="mt-0.5 shrink-0 text-ink-3" />
          <div className="min-w-0 flex-1">
            <p className="flex flex-wrap items-center gap-2 text-sm font-medium text-ink">
              {d.title}
              <span className="text-xs font-normal text-ink-3">v{d.version}</span>
              <Chip status={status === "current" ? "fresh" : status} label={status} />
            </p>
            {d.description && <p className="mt-0.5 text-[13px] text-ink-2">{d.description}</p>}
          </div>
          <div className="flex shrink-0 gap-1.5">
            <button type="button" className={btnGhost} onClick={() => onOpen(d)}>Open<span className="sr-only"> {d.title}</span></button>
            <button type="button" className={btnGhost} onClick={() => onDownload(d)}>Download<span className="sr-only"> {d.filename}</span></button>
          </div>
        </li>
        );
      })}
    </ul>
  );
}
