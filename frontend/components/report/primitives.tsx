"use client";
import { useId, useRef, useState, type ReactNode } from "react";

// The only styling the welcome and report cards use, so a restyle changes this file.
export const cardClass = "rounded-card border border-line bg-canvas p-4";
export const headingClass = "text-sm font-medium text-ink";
export const mutedClass = "text-xs text-ink-2";
export const chipClass = "rounded-full bg-surface px-3 py-1 text-left text-[13px] font-medium text-ink hover:bg-pressed focus:outline-none focus-visible:ring-2 focus-visible:ring-accent disabled:opacity-50";
export const badgeClass = "inline-flex items-center rounded-full bg-surface px-2.5 py-0.5 text-[13px] font-medium text-ink-2 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent";
const inkTip = "w-72 max-w-[min(18rem,calc(100vw-2rem))] rounded-chip bg-ink px-2.5 py-1.5 text-xs leading-5 text-white";
const cardTip = "w-80 max-w-[min(20rem,calc(100vw-2rem))] max-h-[70dvh] overflow-y-auto rounded-xl border border-line bg-canvas p-3 text-[13px] leading-5 text-ink shadow-float";

const TIP_ROOM = 260; // px a tooltip needs below its trigger; with less room it opens upward

/**
 * A hand-written tooltip. It opens on hover and on keyboard focus, closes on Escape or when the
 * pointer and focus both leave, and opens toward the side with room (left or right, up or down), so it stays on a narrow screen.
 * `trigger` is the focusable element and gets `aria-describedby` and whether the tip is open.
 * `card` is the white hover card used for citations; the default is the small ink tooltip.
 */
export function Tip({ trigger, children, card = false, inline = false }: { trigger: (describedBy: string, open: boolean) => ReactNode; children: ReactNode; card?: boolean; inline?: boolean }) {
  const id = useId();
  const box = useRef<HTMLSpanElement>(null);
  const [open, setOpen] = useState(false);
  const [right, setRight] = useState(false);
  const [up, setUp] = useState(false);
  const show = () => {
    const r = box.current?.getBoundingClientRect();
    setRight(r !== undefined && r.left > window.innerWidth / 2);
    setUp(r !== undefined && r.bottom + TIP_ROOM > window.innerHeight);
    setOpen(true);
  };
  return (
    <span ref={box} className={`relative ${inline ? "inline" : "inline-block max-w-full"}`} onMouseEnter={show} onMouseLeave={() => setOpen(false)} onFocus={show}
      onBlur={(e) => { if (!e.currentTarget.contains(e.relatedTarget)) setOpen(false); }} onKeyDown={(e) => { if (e.key === "Escape") setOpen(false); }}>
      {trigger(id, open)}
      {open && <span role="tooltip" id={id} className={`absolute z-30 ${card ? cardTip : inkTip} ${right ? "right-0" : "left-0"} ${up ? "bottom-full mb-1.5" : "top-full mt-1.5"}`}>{children}</span>}
    </span>
  );
}
