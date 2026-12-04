import { chipClass, cardClass, headingClass, mutedClass } from "./primitives";
import type { Capabilities } from "./model";

/** What the agents can do, with example requests that send themselves. The welcome state and the reply to "hi" draw the same card. */
export function CapabilitiesCard({ data, disabled, onSend }: { data: Capabilities; disabled: boolean; onSend: (prompt: string) => void }) {
  return (
    <section aria-label="What I can do" className={`${cardClass} space-y-4`}>
      <h3 className={headingClass}>What I can do</h3>
      {data.agents.map((a) => (
        <div key={a.name} aria-label={a.title} role="group" className="space-y-2">
          <h4 className="text-sm font-medium text-slate-900">{a.title}</h4>
          <p className="text-sm text-slate-700">{a.purpose}</p>
          {a.can.length > 0 && <ul className="list-disc space-y-0.5 pl-5 text-sm text-slate-800">{a.can.map((c) => <li key={c}>{c}</li>)}</ul>}
          {a.examples.length > 0 && (
            <ul aria-label={`Try with ${a.title}`} className="flex flex-wrap gap-1.5">
              {a.examples.map((e) => <li key={e}><button type="button" className={chipClass} disabled={disabled} onClick={() => onSend(e)}>{e}</button></li>)}
            </ul>
          )}
        </div>
      ))}
      <p className={mutedClass}>{data.note}</p>
    </section>
  );
}
