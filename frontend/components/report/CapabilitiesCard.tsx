import { chipClass, mutedClass } from "./primitives";
import type { Capabilities } from "./model";
import { ArrowRight, FileText, Scale, Search } from "../icons";

const ICONS = { research: Search, patent: Scale } as const;

/**
 * What the agents can do. In the empty chat (`welcome`) the example requests are starter cards that send themselves;
 * in the reply to "hi" they are chips. Both read the same data.
 */
export function CapabilitiesCard({ data, disabled, onSend, welcome = false }: { data: Capabilities; disabled: boolean; onSend: (prompt: string) => void; welcome?: boolean }) {
  return (
    <section aria-label="What I can do" className="space-y-6">
      {welcome && (
        <ul aria-label="Starters" className="grid gap-2 sm:grid-cols-2">
          {data.agents.flatMap((a) => a.examples.slice(0, 2).map((e) => ({ agent: a.name, e }))).map(({ agent, e }) => {
            const Icon = ICONS[agent as keyof typeof ICONS] ?? FileText;
            return (
              <li key={e}>
                <button type="button" disabled={disabled} onClick={() => onSend(e)} className="group flex h-full w-full items-start gap-3 rounded-card border border-line p-3.5 text-left text-sm text-ink hover:bg-hover focus:outline-none focus-visible:ring-2 focus-visible:ring-accent disabled:opacity-50">
                  <Icon className="mt-0.5 shrink-0 text-ink-3" />
                  <span className="flex-1">{e}</span>
                  <ArrowRight className="mt-0.5 shrink-0 text-ink-3 opacity-0 transition-opacity group-hover:opacity-100 group-focus-visible:opacity-100" />
                </button>
              </li>
            );
          })}
        </ul>
      )}
      <div className="space-y-4">
        {!welcome && <h3 className="text-sm font-medium text-ink">What I can do</h3>}
        {data.agents.map((a) => (
          <div key={a.name} aria-label={a.title} role="group" className="space-y-1.5">
            <h4 className="text-sm font-medium text-ink">{a.title}</h4>
            <p className="text-sm text-ink-2">{a.purpose}</p>
            {a.can.length > 0 && <ul className="list-disc space-y-0.5 pl-5 text-sm text-ink-2">{a.can.map((c) => <li key={c}>{c}</li>)}</ul>}
            {!welcome && a.examples.length > 0 && (
              <ul aria-label={`Try with ${a.title}`} className="flex flex-wrap gap-1.5 pt-1">
                {a.examples.map((e) => <li key={e}><button type="button" className={chipClass} disabled={disabled} onClick={() => onSend(e)}>{e}</button></li>)}
              </ul>
            )}
          </div>
        ))}
        <p className={mutedClass}>{data.note}</p>
      </div>
    </section>
  );
}
