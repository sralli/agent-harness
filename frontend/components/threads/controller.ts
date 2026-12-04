import { HttpError, type AgUiClient } from "../../app/(chat)/lib/client";
import { parseThread, type ThreadSummary } from "./model";

export interface ThreadsState {
  threads: ThreadSummary[];
  loaded: boolean;
  error: string | null;
  unauthorized: boolean; // the token is missing or expired: the page goes to sign-in
}

export const emptyThreads: ThreadsState = { threads: [], loaded: false, error: null, unauthorized: false };

type Api = Pick<AgUiClient, "threads" | "createThread" | "renameThread" | "deleteThread">;

/** The person's chat list: load it, start a chat, rename and delete. The server owns the order and the titles. */
export class ThreadsController {
  private state: ThreadsState = emptyThreads;
  private readonly listeners = new Set<(s: ThreadsState) => void>();
  private readonly api: Api;

  constructor(api: Api) {
    this.api = api;
  }

  get snapshot(): ThreadsState {
    return this.state;
  }

  subscribe(fn: (s: ThreadsState) => void): () => void {
    this.listeners.add(fn);
    return () => this.listeners.delete(fn);
  }

  private set(next: ThreadsState): void {
    this.state = next;
    this.listeners.forEach((l) => l(next));
  }

  async refresh(): Promise<void> {
    try {
      const rows = await this.api.threads();
      this.set({ threads: rows.map(parseThread), loaded: true, error: null, unauthorized: false });
    } catch (err) {
      const unauthorized = err instanceof HttpError && err.status === 401;
      this.set({ ...this.state, loaded: true, unauthorized, error: err instanceof Error ? err.message : "Chats unavailable" });
    }
  }

  /** The id to open for "New chat": the newest empty chat when there is one (no pile of blank chats), else a fresh one. */
  async newChat(): Promise<string> {
    if (!this.state.loaded) await this.refresh(); // a fresh page must know of the empty chat it already has
    const blank = this.state.threads.find((t) => t.status === "new");
    if (blank) return blank.id;
    const made = parseThread(await this.api.createThread());
    this.set({ ...this.state, threads: [made, ...this.state.threads] });
    return made.id;
  }

  async rename(id: string, title: string): Promise<void> {
    const next = title.trim();
    if (next === "") return;
    const row = parseThread(await this.api.renameThread(id, next));
    this.set({ ...this.state, threads: this.state.threads.map((t) => (t.id === id ? { ...t, title: row.title } : t)) });
  }

  /** Hide a chat from the list; its runs and outputs stay on the server. */
  async remove(id: string): Promise<void> {
    await this.api.deleteThread(id);
    this.set({ ...this.state, threads: this.state.threads.filter((t) => t.id !== id) });
  }
}
