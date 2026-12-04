"use client";
import { useState } from "react";
import { btnPrimary } from "../ui";
import { CHIPS_SHOWN, recheckShown, splitChips, type ChipGroup, type NamedChip, type TurnCard } from "./scenarios";

const SHELL = "space-y-4 rounded-card border border-line bg-canvas p-4";

function Chips({ chips }: { chips: NamedChip[] }) {
  const [all, setAll] = useState(false);
  const { shown, extra } = splitChips(chips, all);
  return (
    <ul className="flex flex-wrap gap-1.5">
      {shown.map((c) => <li key={c.key} className="rounded-full bg-surface px-2.5 py-0.5 text-[13px] font-medium text-ink">{c.name} <span className="text-ink-3">v{c.version}</span></li>)}
      {extra > 0 && <li><button type="button" aria-expanded={false} onClick={() => setAll(true)} className="rounded-full bg-surface px-2.5 py-0.5 text-[13px] font-medium text-ink-2 hover:bg-pressed">+{extra} more</button></li>}
      {all && chips.length > CHIPS_SHOWN && <li><button type="button" aria-expanded onClick={() => setAll(false)} className="px-1 text-xs text-ink-2 underline hover:text-ink">Show fewer</button></li>}
    </ul>
  );
}

function Group({ group }: { group: ChipGroup }) {
  return (
    <section aria-label={group.title} className="space-y-1">
      <h4 className="text-[13px] font-medium text-ink-3">{group.title}</h4>
      <Chips chips={group.chips} />
    </section>
  );
}

/** `running` is true while a run streams or a question or approval is open: the recheck must not run then. */
export function ChangeCard({ card, running, stale, rechecked, onRecheck }: { card: Extract<TurnCard, { type: "change" }>; running: boolean; stale: boolean; rechecked: boolean; onRecheck: () => void }) {
  const shown = recheckShown(card.recheck, stale, rechecked);
  return (
    <section aria-label="Change" className={SHELL}>
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="text-sm font-medium text-ink">Facts changed</h3>
        {card.changes.map((c) => <span key={c.id} className="rounded-full bg-warn-soft px-2 py-0.5 text-xs font-medium text-warn">{c.id} {c.title}</span>)}
      </div>
      <div className="grid gap-3 sm:grid-cols-2">{card.groups.map((g) => <Group key={g.title} group={g} />)}</div>
      {card.questions.length > 0 && (
        <section aria-label="For counsel" className="space-y-1">
          <h4 className="text-[13px] font-medium text-ink-3">For counsel</h4>
          <ul className="list-disc space-y-0.5 pl-5 text-sm text-ink">{card.questions.map((q) => <li key={q}>{q}</li>)}</ul>
        </section>
      )}
      {shown === "button" && <button type="button" className={btnPrimary} disabled={running} onClick={onRecheck}>Recheck affected work</button>}
      {shown === "rechecked" && <p className="text-sm font-medium text-ink-2">Rechecked</p>}
    </section>
  );
}

export function ChangeResultCard({ card }: { card: Extract<TurnCard, { type: "changeResult" }> }) {
  return (
    <section aria-label="Recheck result" className={SHELL}>
      <h3 className="text-sm font-medium text-ink">Recheck result</h3>
      <p className="text-sm text-ink">{card.summary}</p>
      <p className="text-xs text-ink-2">{card.shortlistChanged ? "The shortlist changed." : "The shortlist stayed the same."}</p>
      {card.stillBlocked.length > 0 && <Group group={{ title: "Still blocked", chips: card.stillBlocked }} />}
    </section>
  );
}
