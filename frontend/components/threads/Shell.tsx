"use client";
import { createContext, useCallback, useContext, useEffect, useMemo, useState, useSyncExternalStore, type ReactNode } from "react";
import { usePathname, useRouter } from "next/navigation";
import { AgUiClient } from "../../app/(chat)/lib/client";
import { API_BASE, clearToken, getToken } from "../../app/(chat)/lib/browser";
import { ThreadsController, type ThreadsState } from "./controller";
import { threadIdOf, threadPath } from "./model";
import { Sidebar } from "./Sidebar";

export interface ShellValue {
  client: AgUiClient;
  activeId: string | null;
  refresh: () => void;
  newChat: () => Promise<string>; // the id of the chat to open for "New chat"
  openSidebar: () => void; // the menu button of the chat's header
  sidebarHidden: boolean; // the menu button shows only when the sidebar is out of sight
}

const Shell = createContext<ShellValue | null>(null);
export const useShell = (): ShellValue => {
  const v = useContext(Shell);
  if (v === null) throw new Error("useShell needs the chat shell around it");
  return v;
};

const COLLAPSED_KEY = "harness.sidebar.collapsed";
const MINUTE = 60_000;
const POLL_MS = 3000;
const NARROW = "(max-width: 1023px)";

function useThreadsState(controller: ThreadsController): ThreadsState {
  return useSyncExternalStore((fn) => controller.subscribe(fn), () => controller.snapshot, () => controller.snapshot);
}

const folded = new Set<() => void>();
function readCollapsed(): boolean {
  try { return window.localStorage.getItem(COLLAPSED_KEY) === "1"; } catch { return false; } // blocked storage: the sidebar stays open
}
function writeCollapsed(on: boolean): void {
  try { window.localStorage.setItem(COLLAPSED_KEY, on ? "1" : "0"); } catch { /* not remembered */ }
  folded.forEach((f) => f());
}
function useCollapsed(): boolean {
  return useSyncExternalStore((fn) => { folded.add(fn); return () => folded.delete(fn); }, readCollapsed, () => false);
}

function useNarrow(): boolean {
  const [narrow, setNarrow] = useState(false);
  useEffect(() => {
    const q = window.matchMedia(NARROW);
    const on = () => setNarrow(q.matches);
    on();
    q.addEventListener("change", on);
    return () => q.removeEventListener("change", on);
  }, []);
  return narrow;
}

/** The sidebar and the chat beside it. It owns the chat list, so the list stays put while the open chat changes. */
export function ChatShell({ children }: { children: ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const activeId = threadIdOf(pathname);
  const client = useMemo(() => new AgUiClient(API_BASE, (i, init) => fetch(i, init), getToken), []);
  const controller = useMemo(() => new ThreadsController(client), [client]);
  const list = useThreadsState(controller);
  const narrow = useNarrow();
  const [openFor, setOpen] = useState<string | null>(null); // the slide-over is open for the address it was opened on
  const open = openFor === pathname;
  const collapsed = useCollapsed(); // the wide sidebar, remembered
  const [email, setEmail] = useState<string | null>(null);
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => {
    if (!getToken()) { router.replace("/sign-in"); return; }
    void controller.refresh();
    client.me().then((m) => setEmail(m.email), () => undefined);
  }, [client, controller, router]);
  useEffect(() => { if (list.unauthorized) { clearToken(); router.replace("/sign-in"); } }, [list.unauthorized, router]);
  useEffect(() => { const t = window.setInterval(() => setNow(Date.now()), MINUTE); return () => window.clearInterval(t); }, []);
  const busy = list.threads.some((t) => t.status === "running");
  useEffect(() => { // a chat that is working in the background keeps its dot honest
    if (!busy) return;
    const t = window.setInterval(() => void controller.refresh(), POLL_MS);
    return () => window.clearInterval(t);
  }, [busy, controller]);

  const refresh = useCallback(() => void controller.refresh(), [controller]);
  const goNew = async () => {
    try {
      const id = await newChat();
      if (id !== activeId) router.push(threadPath(id));
      setOpen(null);
    } catch { void controller.refresh(); }
  };
  const toggle = () => {
    if (narrow) { setOpen(null); return; }
    writeCollapsed(true);
  };
  const openSidebar = useCallback(() => {
    if (narrow) { setOpen(pathname); return; }
    writeCollapsed(false);
  }, [narrow, pathname]);
  const newChat = useCallback(() => controller.newChat(), [controller]);
  const value = useMemo<ShellValue>(() => ({ client, activeId, refresh, newChat, openSidebar, sidebarHidden: narrow ? !open : collapsed }), [client, activeId, refresh, newChat, openSidebar, narrow, open, collapsed]);

  return (
    <Shell.Provider value={value}>
      <div className="flex h-dvh">
        <Sidebar threads={list.threads} loaded={list.loaded} error={list.error} activeId={activeId} email={email} now={now} overlay={narrow} open={open} collapsed={collapsed}
          onNew={() => void goNew()} onClose={toggle} onNavigate={() => setOpen(null)}
          onRename={(id, title) => controller.rename(id, title)}
          onDelete={async (id) => { await controller.remove(id); if (id === activeId) await goNew(); }}
          onSignOut={() => { clearToken(); router.replace("/sign-in"); }} />
        {narrow && open && <button type="button" aria-label="Close chats" tabIndex={-1} onClick={() => setOpen(null)} className="fixed inset-0 z-30 cursor-default bg-ink/30" />}
        <div className="min-h-0 min-w-0 flex-1 overflow-hidden" inert={narrow && open}>{children}</div>
      </div>
    </Shell.Provider>
  );
}
