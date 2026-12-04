import type { ReactNode } from "react";

const TONES: Record<string, string> = {
  done: "bg-emerald-50 text-emerald-800 ring-emerald-200",
  fresh: "bg-emerald-50 text-emerald-800 ring-emerald-200",
  running: "bg-blue-50 text-blue-800 ring-blue-200",
  waiting: "bg-amber-50 text-amber-800 ring-amber-200",
  partial: "bg-amber-50 text-amber-800 ring-amber-200",
  blocked: "bg-red-50 text-red-800 ring-red-200",
  failed: "bg-red-50 text-red-800 ring-red-200",
  stale: "bg-orange-50 text-orange-800 ring-orange-200",
};

/** Status or freshness chip. An unknown status gets the neutral tone and is shown as it came. */
export function Chip({ status, reason, label }: { status: string; reason?: string | null; label?: string }) {
  const tone = TONES[status] ?? "bg-slate-100 text-slate-700 ring-slate-200";
  return (
    <span data-mark={status} title={reason ?? undefined} className={`inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium ring-1 ring-inset ${tone}`}>
      {label ?? status}
    </span>
  );
}

const MARKS: Record<string, { glyph: string; tone: string }> = {
  done: { glyph: "\u2713", tone: "text-emerald-700" },
  fresh: { glyph: "\u2713", tone: "text-emerald-700" },
  running: { glyph: "\u25cf", tone: "animate-pulse text-blue-600" },
  waiting: { glyph: "\u25cb", tone: "text-amber-600" },
  partial: { glyph: "\u25d0", tone: "text-amber-600" },
  blocked: { glyph: "\u25a0", tone: "text-red-600" },
  failed: { glyph: "\u2715", tone: "text-red-600" },
  stale: { glyph: "\u25c6", tone: "text-orange-600" },
};

/** Status by shape and colour together, so it does not rest on colour alone. */
export function StatusMark({ status }: { status: string }) {
  const m = MARKS[status] ?? { glyph: "?", tone: "text-slate-500" };
  return <span aria-label={status} role="img" data-status={status} className={`inline-block w-4 text-center text-sm leading-none ${m.tone}`}>{m.glyph}</span>;
}

export function Card({ label, title, children, tone = "border-slate-200" }: { label?: string; title: string; children: ReactNode; tone?: string }) {
  return (
    <section aria-label={label} className={`rounded-lg border ${tone} bg-white p-4 shadow-sm`}>
      <h3 className="mb-3 text-sm font-semibold text-slate-900">{title}</h3>
      {children}
    </section>
  );
}

export const btn = "rounded-md px-3 py-1.5 text-sm font-medium focus:outline-none focus-visible:ring-2 focus-visible:ring-slate-400 disabled:opacity-50";
export const btnPrimary = `${btn} bg-slate-900 text-white hover:bg-slate-700`;
export const btnGhost = `${btn} border border-slate-300 bg-white text-slate-800 hover:bg-slate-50`;
export const input = "w-full rounded-md border border-slate-300 bg-white px-2 py-1.5 text-sm";
