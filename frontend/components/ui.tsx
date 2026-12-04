import type { ReactNode } from "react";
import { Check, Square } from "./icons";

// Colour only where it means something: a failed, blocked, stale or waiting thing. Everything else is ink on white.
const TONES: Record<string, string> = {
  waiting: "bg-warn-soft text-warn",
  partial: "bg-warn-soft text-warn",
  stale: "bg-warn-soft text-warn",
  blocked: "bg-bad-soft text-bad",
  failed: "bg-bad-soft text-bad",
};

/** Status or freshness chip. Fine and finished work gets the quiet neutral chip; only exceptions are tinted. */
export function Chip({ status, reason, label }: { status: string; reason?: string | null; label?: string }) {
  const tone = TONES[status] ?? "bg-surface text-ink-2";
  return (
    <span data-mark={status} title={reason ?? undefined} className={`inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium ${tone}`}>
      {label ?? status}
    </span>
  );
}

const MARKS: Record<string, { glyph: ReactNode; tone: string }> = {
  done: { glyph: <Check width={14} height={14} strokeWidth={2.25} />, tone: "text-ink-3" },
  fresh: { glyph: <Check width={14} height={14} strokeWidth={2.25} />, tone: "text-ink-3" },
  stopped: { glyph: <Square width={10} height={10} />, tone: "text-ink-3" },
  running: { glyph: "●", tone: "pulse-dot text-ink" },
  waiting: { glyph: "○", tone: "text-warn" },
  partial: { glyph: "◐", tone: "text-warn" },
  blocked: { glyph: "■", tone: "text-bad" },
  failed: { glyph: "✕", tone: "text-bad" },
  stale: { glyph: "◆", tone: "text-warn" },
};

/** Status by shape and colour together, so it does not rest on colour alone. */
export function StatusMark({ status }: { status: string }) {
  const m = MARKS[status] ?? { glyph: "?", tone: "text-ink-3" };
  return <span aria-label={status} role="img" data-status={status} className={`inline-flex h-4 w-4 items-center justify-center text-sm leading-none ${m.tone}`}>{m.glyph}</span>;
}

/** One surface level: white, a hairline, 16px padding. A card never sits inside another card. */
export function Card({ label, title, children, tone = "border-line" }: { label?: string; title: string; children: ReactNode; tone?: string }) {
  return (
    <section aria-label={label} className={`rounded-card border ${tone} bg-canvas p-4`}>
      <h3 className="mb-3 text-sm font-medium text-ink">{title}</h3>
      {children}
    </section>
  );
}

export const btn = "rounded-full px-4 py-1.5 text-sm font-medium focus:outline-none focus-visible:ring-2 focus-visible:ring-accent focus-visible:ring-offset-1 disabled:opacity-50";
export const btnPrimary = `${btn} bg-ink text-white hover:bg-ink/85`;
export const btnGhost = `${btn} bg-surface text-ink hover:bg-pressed`;
export const input = "w-full rounded-lg border border-line-strong bg-canvas px-3 py-2 text-sm text-ink placeholder:text-ink-3 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent";
