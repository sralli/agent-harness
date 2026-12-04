import type { TurnCard } from "./scenarios";

type Props<T extends TurnCard["type"]> = { card: Extract<TurnCard, { type: T }> };
const SHELL = "space-y-1.5 rounded-lg border bg-white p-4 text-sm shadow-sm";

export function BlockedCallCard({ card }: Props<"blocked">) {
  return (
    <section aria-label="Tool call blocked" className={`${SHELL} border-red-300`}>
      <h3 className="font-semibold text-red-800">Tool call blocked</h3>
      <p className="text-slate-800"><span className="font-mono">{card.tool}</span> was refused{card.agent ? ` for the ${card.agent} agent` : ""}. Nothing was sent.</p>
    </section>
  );
}

export function PartialCard({ card }: Props<"partial">) {
  return (
    <section aria-label="Partial result" className={`${SHELL} border-amber-300`}>
      <h3 className="font-semibold text-amber-900">{card.limit ? "Partial result: limit reached" : "Partial result"}</h3>
      <p className="text-slate-800">Saved: {card.saved.length > 0 ? card.saved.join(", ") : "nothing yet"}.</p>
      <p className="text-slate-800">Stays unverified: {card.unverified.length > 0 ? card.unverified.join("; ") : "whatever the run did not reach"}.</p>
    </section>
  );
}

export function ResumedCard({ card }: Props<"resumed">) {
  return (
    <section aria-label="Resumed after restart" className={`${SHELL} border-slate-300`}>
      <h3 className="font-semibold text-slate-900">Resumed after restart</h3>
      <p className="text-slate-800">Picked up {card.resumed} {card.resumed === 1 ? "run" : "runs"} and settled {card.settled} {card.settled === 1 ? "send" : "sends"} from the saved records.</p>
    </section>
  );
}

export function FormStatusCard({ card }: Props<"form">) {
  const cells: [string, number, string][] = [
    ["Complete", card.counts.complete, "text-emerald-700"],
    ["Missing", card.counts.missing, "text-red-700"],
    ["Needs counsel", card.counts.needs_counsel, "text-amber-700"],
  ];
  return (
    <section aria-label="Form status" className={`${SHELL} border-slate-300`}>
      <h3 className="font-semibold text-slate-900">{card.name}</h3>
      <dl className="flex gap-6">
        {cells.map(([label, n, tone]) => <div key={label}><dd className={`text-lg font-semibold tabular-nums ${tone}`}>{n}</dd><dt className="text-xs text-slate-500">{label}</dt></div>)}
      </dl>
    </section>
  );
}
