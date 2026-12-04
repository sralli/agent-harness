"use client";
import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import Link from "next/link";
import { LogOut, More, Pencil, PanelLeft, Plus, Trash } from "../icons";
import { hasDot, relativeTime, STATUS_WORDS, threadPath, type ThreadSummary } from "./model";

export interface SidebarProps {
  threads: ThreadSummary[];
  loaded: boolean;
  error: string | null;
  activeId: string | null;
  email: string | null;
  now: number;
  overlay: boolean; // narrow screens: a slide-over with dialog behaviour
  open: boolean; // the slide-over is showing (narrow screens)
  collapsed: boolean; // the wide sidebar is folded away
  onNew: () => void;
  onRename: (id: string, title: string) => Promise<void>;
  onDelete: (id: string) => Promise<void>;
  onSignOut: () => void;
  onClose: () => void; // collapse (wide) or dismiss the slide-over (narrow)
  onNavigate: () => void; // a chat was chosen: the slide-over closes
}

const ROW = "flex h-9 min-w-0 flex-1 items-center gap-2 rounded-lg px-2.5 text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-accent";
const ICON_BTN = "flex size-8 shrink-0 items-center justify-center rounded-lg text-ink-3 hover:bg-hover hover:text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent";

function Dot({ status }: { status: ThreadSummary["status"] }) {
  if (!hasDot(status)) return null;
  const tone = status === "running" ? "bg-ink pulse-dot" : "bg-warn";
  return <span role="img" aria-label={STATUS_WORDS[status]} className={`size-2 shrink-0 rounded-full ${tone}`} />;
}

type Mode = "idle" | "menu" | "rename" | "delete";

function Item({ t, active, now, onRename, onDelete, onNavigate }: { t: ThreadSummary; active: boolean; now: number; onRename: SidebarProps["onRename"]; onDelete: SidebarProps["onDelete"]; onNavigate: () => void }) {
  const [mode, setMode] = useState<Mode>("idle");
  const [draft, setDraft] = useState(t.title);
  const [failed, setFailed] = useState(false);
  const menuBtn = useRef<HTMLButtonElement>(null);
  const field = useRef<HTMLInputElement>(null);
  useEffect(() => { if (mode === "rename") field.current?.select(); }, [mode]);
  const back = () => { setMode("idle"); setFailed(false); requestAnimationFrame(() => menuBtn.current?.focus()); };
  const save = async () => {
    const next = draft.trim();
    if (next === "" || next === t.title) { back(); return; }
    try { await onRename(t.id, next); back(); } catch { setFailed(true); }
  };
  const remove = async () => { try { await onDelete(t.id); } catch { setFailed(true); } };
  const menuKeys = (e: KeyboardEvent<HTMLElement>) => {
    if (e.key === "Escape") { e.stopPropagation(); back(); }
  };

  if (mode === "rename") {
    return (
      <li className="px-1">
        <input ref={field} aria-label="Chat name" value={draft} maxLength={120} onChange={(e) => setDraft(e.target.value)} onBlur={() => void save()}
          onKeyDown={(e) => { if (e.key === "Enter") void save(); if (e.key === "Escape") { e.stopPropagation(); setDraft(t.title); back(); } }}
          className="h-9 w-full rounded-lg border border-line-strong bg-canvas px-2.5 text-sm text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent" />
        {failed && <p role="alert" className="px-2.5 pt-1 text-xs text-bad">Could not rename. Try again.</p>}
      </li>
    );
  }
  if (mode === "delete") {
    return (
      <li className="rounded-lg border border-line px-2.5 py-2" onKeyDown={menuKeys}>
        <p className="text-sm text-ink">Delete this chat?</p>
        <p className="mt-0.5 text-xs text-ink-3">It leaves your list. Saved work stays on record.</p>
        {failed && <p role="alert" className="mt-1 text-xs text-bad">Could not delete. Try again.</p>}
        <div className="mt-2 flex gap-2">
          <button type="button" autoFocus onClick={() => void remove()} className="rounded-full bg-ink px-3 py-1 text-xs font-medium text-white hover:bg-ink/85 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent focus-visible:ring-offset-1">Delete</button>
          <button type="button" onClick={back} className="rounded-full bg-surface px-3 py-1 text-xs font-medium text-ink hover:bg-pressed focus:outline-none focus-visible:ring-2 focus-visible:ring-accent">Cancel</button>
        </div>
      </li>
    );
  }
  return (
    <li className="group relative flex items-center">
      <Link href={threadPath(t.id)} data-thread-link aria-current={active ? "page" : undefined} onClick={onNavigate}
        className={`${ROW} ${active ? "bg-pressed text-ink" : "text-ink-2 hover:bg-hover hover:text-ink"} group-hover:pr-9 group-has-[button:focus-visible]:pr-9`}>
        <span className="min-w-0 flex-1 truncate">{t.title}</span>
        <Dot status={t.status} />
        <span className="shrink-0 text-xs text-ink-3 group-hover:hidden group-has-[button:focus-visible]:hidden max-lg:hidden">{t.status === "new" ? "" : relativeTime(t.updatedAt, now)}</span>
      </Link>
      <button ref={menuBtn} type="button" aria-label={`Options for ${t.title}`} aria-haspopup="menu" aria-expanded={mode === "menu"} onClick={() => setMode(mode === "menu" ? "idle" : "menu")}
        className={`${ICON_BTN} absolute right-0.5 opacity-0 focus:opacity-100 group-focus-within:opacity-100 group-hover:opacity-100 max-lg:opacity-100`}>
        <More />
      </button>
      {mode === "menu" && (
        <div role="menu" aria-label={`Options for ${t.title}`} onKeyDown={menuKeys} onBlur={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node | null) && e.relatedTarget !== menuBtn.current) setMode("idle"); }}
          className="absolute right-0 top-9 z-20 w-40 rounded-xl bg-canvas p-1 shadow-float">
          <button role="menuitem" type="button" autoFocus onClick={() => { setDraft(t.title); setMode("rename"); }} className="flex w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-left text-sm text-ink hover:bg-hover focus:bg-hover focus:outline-none"><Pencil /> Rename</button>
          <button role="menuitem" type="button" onClick={() => setMode("delete")} className="flex w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-left text-sm text-bad hover:bg-hover focus:bg-hover focus:outline-none"><Trash /> Delete</button>
        </div>
      )}
    </li>
  );
}

/** The chat list. On wide screens it sits beside the chat and collapses; on narrow ones it slides over it. */
export function Sidebar(p: SidebarProps) {
  const panel = useRef<HTMLElement>(null);
  const list = useRef<HTMLUListElement>(null);
  const [account, setAccount] = useState(false);
  const hidden = p.overlay ? !p.open : p.collapsed;

  useEffect(() => { // a slide-over takes focus when it opens
    if (p.overlay && p.open) panel.current?.querySelector<HTMLElement>("[data-new-chat]")?.focus();
  }, [p.overlay, p.open]);

  const keys = (e: KeyboardEvent<HTMLElement>) => {
    if (e.key === "Escape" && p.overlay && p.open) { e.stopPropagation(); p.onClose(); return; }
    if (p.overlay && e.key === "Tab") { // keep focus inside the slide-over
      const items = [...(panel.current?.querySelectorAll<HTMLElement>("a[href], button:not([disabled]), input") ?? [])].filter((el) => el.offsetParent !== null);
      const first = items[0], last = items[items.length - 1];
      if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last?.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first?.focus(); }
    }
  };
  const arrows = (e: KeyboardEvent<HTMLUListElement>) => {
    if (e.key !== "ArrowDown" && e.key !== "ArrowUp" && e.key !== "Home" && e.key !== "End") return;
    const links = [...(list.current?.querySelectorAll<HTMLElement>("[data-thread-link]") ?? [])];
    const at = links.indexOf(document.activeElement as HTMLElement);
    if (at < 0) return;
    e.preventDefault();
    const next = e.key === "Home" ? 0 : e.key === "End" ? links.length - 1 : Math.min(links.length - 1, Math.max(0, at + (e.key === "ArrowDown" ? 1 : -1)));
    links[next]?.focus();
  };

  return (
    <aside ref={panel} aria-label="Chats" role={p.overlay ? "dialog" : undefined} aria-modal={p.overlay ? true : undefined} aria-hidden={hidden ? true : undefined} inert={hidden}
      onKeyDown={keys}
      className={`z-40 flex w-[272px] shrink-0 flex-col border-r border-line bg-canvas transition-transform duration-200 ease-out motion-reduce:transition-none max-lg:fixed max-lg:inset-y-0 max-lg:left-0 ${p.open ? "max-lg:translate-x-0 max-lg:shadow-float" : "max-lg:-translate-x-full"} ${p.collapsed ? "lg:hidden" : ""}`}>
      <div className="flex items-center gap-1 p-2">
        <button type="button" data-new-chat onClick={p.onNew} className="flex h-9 min-w-0 flex-1 items-center gap-2 rounded-lg px-2.5 text-sm font-medium text-ink hover:bg-hover focus:outline-none focus-visible:ring-2 focus-visible:ring-accent">
          <Plus /> New chat
        </button>
        <button type="button" aria-label={p.overlay ? "Close chats" : "Collapse sidebar"} title={p.overlay ? "Close" : "Collapse sidebar"} onClick={p.onClose} className={ICON_BTN}><PanelLeft /></button>
      </div>
      <nav aria-label="Your chats" className="min-h-0 flex-1 overflow-y-auto px-2 pb-2">
        {p.error && <p role="alert" className="px-2.5 py-2 text-xs text-bad">Your chats could not load.</p>}
        {p.loaded && p.threads.length === 0 && !p.error && <p className="px-2.5 py-2 text-sm text-ink-3">No chats yet.</p>}
        <ul ref={list} onKeyDown={arrows} className="space-y-0.5">
          {p.threads.map((t) => <Item key={t.id} t={t} active={t.id === p.activeId} now={p.now} onRename={p.onRename} onDelete={p.onDelete} onNavigate={p.onNavigate} />)}
        </ul>
      </nav>
      <div className="relative border-t border-line p-2">
        {account && (
          <div role="menu" aria-label="Account" onKeyDown={(e) => { if (e.key === "Escape") { e.stopPropagation(); setAccount(false); } }} className="absolute inset-x-2 bottom-14 z-20 rounded-xl bg-canvas p-1 shadow-float">
            <button role="menuitem" type="button" autoFocus onClick={p.onSignOut} className="flex w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-left text-sm text-ink hover:bg-hover focus:bg-hover focus:outline-none"><LogOut /> Sign out</button>
          </div>
        )}
        <button type="button" aria-haspopup="menu" aria-expanded={account} onClick={() => setAccount(!account)} className="flex h-10 w-full items-center gap-2 rounded-lg px-2.5 text-left hover:bg-hover focus:outline-none focus-visible:ring-2 focus-visible:ring-accent">
          <span aria-hidden="true" className="flex size-6 shrink-0 items-center justify-center rounded-full bg-ink text-xs font-medium uppercase text-white">{(p.email ?? "?").slice(0, 1)}</span>
          <span className="min-w-0 flex-1 truncate text-sm text-ink-2">{p.email ?? "Signed in"}</span>
        </button>
      </div>
    </aside>
  );
}
