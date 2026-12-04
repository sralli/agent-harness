"use client";
import { useState } from "react";

/** A small chip with an id in it; clicking copies the id. */
export function CopyChip({ value }: { value: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <button
      type="button"
      title="Copy id"
      className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[11px] text-slate-600 hover:bg-slate-200"
      onClick={() => { void navigator.clipboard?.writeText(value).then(() => setCopied(true)).catch(() => setCopied(false)); }}
    >
      {copied ? "copied" : value}
    </button>
  );
}
