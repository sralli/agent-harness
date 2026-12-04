"use client";
import { useState } from "react";

/** A small chip with an id in it; clicking copies the id. */
export function CopyChip({ value }: { value: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <button
      type="button"
      title="Copy id"
      className="rounded bg-surface px-1.5 py-0.5 font-mono text-[11px] text-ink-2 hover:bg-pressed"
      onClick={() => { void navigator.clipboard?.writeText(value).then(() => setCopied(true)).catch(() => setCopied(false)); }}
    >
      {copied ? "copied" : value}
    </button>
  );
}
