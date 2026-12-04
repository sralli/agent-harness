import { StatusMark } from "../ui";
import type { TrackerState } from "./model";
import { phases } from "./views";

/** The phases as a stepper: how many steps each has, and why one cannot go on. */
export function PlanTab({ state }: { state: TrackerState }) {
  const list = phases(state);
  if (list.length === 0) return <p className="text-sm text-slate-500">No run yet.</p>;
  return (
    <ol aria-label="Plan" className="space-y-0">
      {list.map((p, i) => (
        <li key={p.phase} data-status={p.status} className="relative flex gap-3 pb-4 last:pb-0">
          {i < list.length - 1 && <span aria-hidden className="absolute left-2 top-5 h-full w-px bg-slate-200" />}
          <span className="relative z-10 mt-0.5 bg-white"><StatusMark status={p.status} /></span>
          <div className="min-w-0">
            <p className="text-sm font-medium text-slate-900">{p.label} <span className="ml-1 text-xs font-normal text-slate-500">{p.steps} {p.steps === 1 ? "step" : "steps"}</span></p>
            {p.reason && <p className="text-xs text-slate-600">{p.reason}</p>}
          </div>
        </li>
      ))}
    </ol>
  );
}
