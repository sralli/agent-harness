import { ArrowRight } from "../icons";
import { FOLLOW_UPS_SHOWN, type FollowUp } from "../report/model";

/** Up to three rows under the newest answer. A click puts the question in the composer; sending stays the person's choice. */
export function FollowUps({ items, onPick }: { items: FollowUp[]; onPick: (prompt: string) => void }) {
  if (items.length === 0) return null;
  return (
    <ul aria-label="Follow-ups" className="divide-y divide-line border-y border-line">
      {items.slice(0, FOLLOW_UPS_SHOWN).map((f) => (
        <li key={f.label}>
          <button type="button" title={f.prompt} onClick={() => onPick(f.prompt)}
            className="flex w-full items-center justify-between gap-3 px-1 py-3 text-left text-[15px] text-ink hover:bg-hover focus:outline-none focus-visible:ring-2 focus-visible:ring-accent">
            <span>{f.label}</span>
            <ArrowRight className="shrink-0 text-ink-3" />
          </button>
        </li>
      ))}
    </ul>
  );
}
