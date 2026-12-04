"use client";
import { useEffect, useRef, type FormEvent, type KeyboardEvent } from "react";
import { ArrowUp, Square } from "../icons";

const MAX_HEIGHT = 200;

/**
 * The pill composer. Enter sends, Shift+Enter adds a line, and a key press that confirms an IME choice never sends.
 * Typing stays open while a run streams; only sending waits. With an empty box and a run going, the round button stops it, except while an approval or answer is being processed.
 */
export function Composer({ value, onChange, onSend, onStop, running, answering, canSend, placeholder, autoFocus, focusTick }: {
  value: string; onChange: (v: string) => void; onSend: (text: string) => void; onStop: () => void;
  running: boolean; answering: boolean; canSend: boolean; placeholder: string; autoFocus: boolean; focusTick: number;
}) {
  const box = useRef<HTMLTextAreaElement>(null);
  useEffect(() => { // the box grows with its text, up to a cap
    const el = box.current;
    if (el === null) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, MAX_HEIGHT)}px`;
  }, [value]);
  useEffect(() => { if (autoFocus && window.matchMedia?.("(pointer: fine)").matches) box.current?.focus(); }, [autoFocus]);
  useEffect(() => { if (focusTick > 0) box.current?.focus(); }, [focusTick]); // a follow-up filled the box
  const empty = value.trim() === "";
  const stopping = running && empty && !answering; // an answer being processed must finish: no Stop
  const submit = (e?: FormEvent) => {
    e?.preventDefault();
    if (stopping) { onStop(); return; }
    if (empty || !canSend) return;
    onSend(value);
    box.current?.focus({ preventScroll: true }); // after a send the box keeps the cursor; a finished run never takes it
  };
  const onKey = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key !== "Enter" || e.shiftKey || e.nativeEvent.isComposing) return;
    e.preventDefault();
    if (!empty && canSend) submit();
  };
  return (
    <form aria-label="Composer" onSubmit={submit} onClick={() => box.current?.focus()}
      className="flex cursor-text items-end gap-2 rounded-composer bg-canvas py-2 pl-5 pr-2 shadow-float">
      <textarea ref={box} rows={1} value={value} aria-label="Message" placeholder={placeholder} onChange={(e) => onChange(e.target.value)} onKeyDown={onKey}
        className="max-h-[200px] min-h-8 flex-1 resize-none self-center bg-transparent py-1 text-base leading-6 text-ink placeholder:text-ink-3 focus:outline-none" />
      <button type="submit" aria-label={stopping ? "Stop" : "Send"} disabled={!stopping && (empty || !canSend)}
        className="flex size-10 shrink-0 items-center justify-center rounded-full bg-ink text-white hover:bg-ink/85 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent focus-visible:ring-offset-2 disabled:bg-pressed disabled:text-ink-3">
        {stopping ? <Square /> : <ArrowUp />}
      </button>
    </form>
  );
}
