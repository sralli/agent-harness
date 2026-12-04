import type { TurnCard } from "./scenarios";

type Props<T extends TurnCard["type"]> = { card: Extract<TurnCard, { type: T }> };
const SHELL = "space-y-1.5 rounded-card border border-line bg-canvas p-4 text-sm";

export function BlockedCallCard({ card }: Props<"blocked">) {
  return (
    <section aria-label="Tool call blocked" className={SHELL}>
      <h3 className="font-medium text-bad">Tool call blocked</h3>
      <p className="text-ink">A tool call was refused{card.agent ? ` for the ${card.agent} agent` : ""}. Nothing was sent.</p>
    </section>
  );
}

export function PartialCard({ card }: Props<"partial">) {
  return (
    <section aria-label="Partial result" className={SHELL}>
      <h3 className="font-medium text-warn">{card.limit ? "Partial result: limit reached" : "Partial result"}</h3>
      <p className="text-ink">Saved: {card.saved.length > 0 ? card.saved.join(", ") : "nothing yet"}.</p>
      <p className="text-ink">Stays unverified: {card.unverified.length > 0 ? card.unverified.join("; ") : "whatever the run did not reach"}.</p>
    </section>
  );
}

export function ResumedCard({ card }: Props<"resumed">) {
  return (
    <section aria-label="Resumed after restart" className={SHELL}>
      <h3 className="font-medium text-ink">Resumed after restart</h3>
      <p className="text-ink">Picked up {card.resumed} {card.resumed === 1 ? "run" : "runs"} and settled {card.settled} {card.settled === 1 ? "send" : "sends"} from the saved records.</p>
    </section>
  );
}

export function FormStatusCard({ card }: Props<"form">) {
  const cells: [string, number, string][] = [
    ["Complete", card.counts.complete, "text-ink"],
    ["Missing", card.counts.missing, card.counts.missing > 0 ? "text-bad" : "text-ink"],
    ["Needs counsel", card.counts.needs_counsel, card.counts.needs_counsel > 0 ? "text-warn" : "text-ink"],
  ];
  return (
    <section aria-label="Form status" className={SHELL}>
      <h3 className="font-medium text-ink">{card.name}</h3>
      <dl className="flex gap-6">
        {cells.map(([label, n, tone]) => <div key={label}><dd className={`text-lg font-medium tabular-nums ${tone}`}>{n}</dd><dt className="text-[13px] text-ink-3">{label}</dt></div>)}
      </dl>
    </section>
  );
}
