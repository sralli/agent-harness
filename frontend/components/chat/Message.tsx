"use client";
import { useState } from "react";
import { useSmoothStreamText } from "../../app/(chat)/lib/useSmoothStreamText";
import { Check, Copy, Retry } from "../icons";
import { Markdown, type Cites } from "./Markdown";

function Action({ label, onClick, children }: { label: string; onClick: () => void; children: React.ReactNode }) {
  return (
    <button type="button" aria-label={label} title={label} onClick={onClick}
      className="flex size-7 items-center justify-center rounded-lg text-ink-3 hover:bg-hover hover:text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent">
      {children}
    </button>
  );
}

function CopyAction({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <Action label={copied ? "Copied" : "Copy"} onClick={() => { void navigator.clipboard?.writeText(text).then(() => { setCopied(true); window.setTimeout(() => setCopied(false), 1500); }).catch(() => setCopied(false)); }}>
      {copied ? <Check /> : <Copy />}
    </Action>
  );
}

const HOVER = "flex gap-0.5 opacity-0 transition-opacity group-focus-within:opacity-100 group-hover:opacity-100";

/** What the person sent: a right-aligned pill that lifts in; copy shows on hover or focus. */
export function UserMessage({ text }: { text: string }) {
  return (
    <div className="group flex flex-col items-end gap-1">
      <p className="lift max-w-[85%] whitespace-pre-wrap break-words rounded-bubble bg-surface px-4 py-2.5 text-sm leading-6">{text}</p>
      <div className={HOVER}><CopyAction text={text} /></div>
    </div>
  );
}

/** An assistant reply as full-width prose, revealed word by word while it streams. Copy (and retry on the newest) show on hover or focus. */
export function AssistantMessage({ text, streamingNow, cites, onRetry }: { text: string; streamingNow: boolean; cites: Cites | null; onRetry: (() => void) | null }) {
  const shown = useSmoothStreamText(text, true);
  const done = shown.length >= text.length && !streamingNow;
  if (text === "") return null;
  return (
    <div className="group space-y-1">
      <Markdown text={shown} streaming={!done} cites={cites} />
      {done && (
        <div className={HOVER}>
          <CopyAction text={text} />
          {onRetry && <Action label="Retry" onClick={onRetry}><Retry /></Action>}
        </div>
      )}
    </div>
  );
}
