"use client";
import { useId, useRef, useState, type ReactNode } from "react";

// The only styling the welcome and report cards use, so a restyle changes this file.
export const cardClass = "rounded-lg border border-slate-200 bg-white p-4 shadow-sm";
export const headingClass = "text-sm font-semibold text-slate-900";
export const mutedClass = "text-xs text-slate-600";
export const chipClass = "rounded-full border border-slate-300 bg-white px-2.5 py-1 text-left text-xs text-slate-800 hover:bg-slate-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-slate-400 disabled:opacity-50";
export const badgeClass = "inline-flex items-center rounded-full bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-700 ring-1 ring-inset ring-slate-200";
export const tipClass = "absolute z-30 w-72 max-w-[min(18rem,calc(100vw-2rem))] rounded-md border border-slate-300 bg-white p-2 text-xs text-slate-800 shadow-lg";

const TIP_ROOM = 260; // px a tooltip needs below its trigger; with less room it opens upward

/**
 * A hand-written tooltip. It opens on hover and on keyboard focus, closes on Escape or when the
 * pointer and focus both leave, and opens toward the side with room (left or right, up or down), so it stays on a narrow screen.
 * `trigger` is the focusable element and gets `aria-describedby`.
 */
export function Tip({ trigger, children }: { trigger: (describedBy: string) => ReactNode; children: ReactNode }) {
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
    <span ref={box} className="relative inline-block max-w-full" onMouseEnter={show} onMouseLeave={() => setOpen(false)} onFocus={show}
      onBlur={(e) => { if (!e.currentTarget.contains(e.relatedTarget)) setOpen(false); }} onKeyDown={(e) => { if (e.key === "Escape") setOpen(false); }}>
      {trigger(id)}
      {open && <span role="tooltip" id={id} className={`${tipClass} ${right ? "right-0" : "left-0"} ${up ? "bottom-full mb-1" : "top-full mt-1"}`}>{children}</span>}
    </span>
  );
}
