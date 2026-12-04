import { targetOfChip, type ArtifactTarget } from "../artifacts/open";
import { outputChips } from "../tracker/views";
import type { TrackerState } from "../tracker/model";
import { FileText } from "../icons";

const SHOWN = 4;

/** The files a run made, as compact cards; each opens in the viewer. */
export function OutputChips({ tracker, onOpen, onArtifact }: { tracker: TrackerState; onOpen: (id: string | null) => void; onArtifact: (t: ArtifactTarget) => void }) {
  const chips = outputChips(tracker);
  if (chips.length === 0) return null;
  const extra = chips.length - SHOWN;
  const base = "flex items-center gap-2 rounded-xl border border-line px-3 py-2 text-[13px] text-ink hover:bg-hover focus:outline-none focus-visible:ring-2 focus-visible:ring-accent";
  return (
    <ul aria-label="Outputs" className="flex flex-wrap gap-2">
      {chips.slice(0, SHOWN).map((c) => (
        <li key={c.id}><button type="button" className={base} onClick={() => onArtifact(targetOfChip(c))}><FileText className="text-ink-3" />{c.name} <span className="text-ink-3">v{c.version}</span></button></li>
      ))}
      {extra > 0 && <li><button type="button" className={`${base} text-ink-2`} onClick={() => onOpen(null)}>{extra} more</button></li>}
    </ul>
  );
}
