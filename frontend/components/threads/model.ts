import type { RawThread, ThreadStatus } from "../../app/(chat)/lib/contract";

/** One chat in the sidebar. */
export interface ThreadSummary {
  id: string;
  title: string;
  updatedAt: number; // ms since the epoch
  agent: string | null; // the agent that did the newest run; null before any run
  status: ThreadStatus;
}

const STATUSES = new Set<string>(["new", "running", "waiting", "done", "partial", "blocked", "stopped", "failed"]);

export function parseThread(raw: RawThread): ThreadSummary {
  return {
    id: raw.id,
    title: raw.title,
    updatedAt: Date.parse(raw.updated_at),
    agent: typeof raw.agent === "string" ? raw.agent : null,
    status: STATUSES.has(raw.status) ? raw.status : "done",
  };
}

/** The route of a chat. The address is the chat: reload, back and forward land on the same one. */
export const NEW_CHAT_PATH = "/chat";
export const threadPath = (id: string): string => `/chat/${encodeURIComponent(id)}`;

/** The chat id in an address like /chat/abc, or null for /chat and other pages. */
export function threadIdOf(pathname: string): string | null {
  const m = /^\/chat\/([^/]+)\/?$/.exec(pathname);
  return m === null ? null : decodeURIComponent(m[1]);
}

const MINUTE = 60_000;
const HOUR = 60 * MINUTE;
const DAY = 24 * HOUR;

/** "now", "5 min", "3 h", "Yesterday", a weekday within the week, otherwise a short date. */
export function relativeTime(at: number, now: number): string {
  const age = now - at;
  if (!Number.isFinite(age) || age < MINUTE) return "Now";
  if (age < HOUR) return `${Math.floor(age / MINUTE)} min`;
  if (age < DAY) return `${Math.floor(age / HOUR)} h`;
  if (age < 2 * DAY) return "Yesterday";
  const date = new Date(at);
  if (age < 7 * DAY) return date.toLocaleDateString("en-US", { weekday: "short" });
  return date.toLocaleDateString("en-US", { month: "short", day: "numeric" });
}

/** The words for the status dot; only "running" and "waiting" get a dot. */
export const STATUS_WORDS: Record<ThreadStatus, string> = {
  new: "Empty",
  running: "Running",
  waiting: "Waiting for you",
  done: "Done",
  partial: "Partly done",
  blocked: "Needs a decision",
  stopped: "Stopped",
  failed: "Failed",
};

/** The chats the list shows: an empty chat is listed only while it is the open one. */
export const listed = (threads: ThreadSummary[], activeId: string | null): ThreadSummary[] => threads.filter((t) => t.status !== "new" || t.id === activeId);

export const hasDot = (s: ThreadStatus): boolean => s === "running" || s === "waiting";
