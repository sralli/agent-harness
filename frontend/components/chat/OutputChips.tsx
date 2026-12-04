import { targetOfChip, type ArtifactTarget } from "../artifacts/open";
import { outputChips } from "../tracker/views";
import type { TrackerState } from "../tracker/model";

const SHOWN = 4;

/** Named outputs of a run; each opens the artifact in the viewer. */
export function OutputChips({ tracker, onOpen, onArtifact }: { tracker: TrackerState; onOpen: (id: string | null) => void; onArtifact: (t: ArtifactTarget) => void }) {
  const chips = outputChips(tracker);
  if (chips.length === 0) return null;
  const extra = chips.length - SHOWN;
  const base = "rounded-full border border-slate-300 bg-white px-2.5 py-1 text-xs text-slate-800 hover:bg-slate-50";
  return (
    <ul aria-label="Outputs" className="flex flex-wrap gap-1.5">
      {chips.slice(0, SHOWN).map((c) => (
        <li key={c.id}><button type="button" className={base} onClick={() => onArtifact(targetOfChip(c))}>{c.name} <span className="text-slate-500">v{c.version}</span></button></li>
      ))}
      {extra > 0 && <li><button type="button" className={`${base} text-slate-600`} onClick={() => onOpen(null)}>+{extra} more</button></li>}
    </ul>
  );
}
