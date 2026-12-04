import { AgUiClient } from "./client";
import { initialState, reduce, withSteps, type ChatState } from "./chatState";
import type { AgUiEvent, ApprovalInterrupt, QuestionInterrupt, ResumePayload } from "./contract";
import { answerPayload, approvePayload, editPayload, rejectPayload } from "./resume";

const HISTORY_TURNS = 6; // earlier messages sent with each new one

export interface SavedSession {
  threadId: string;
  runId: string;
  pending: boolean; // a card was open, so a reload must reconnect to show it again
}

export interface SessionStore {
  load(): SavedSession | null;
  save(v: SavedSession): void;
}

/** Owns the chat state; the React page subscribes to it. All server traffic goes through the client. */
export class ChatController {
  private state: ChatState = initialState;
  private readonly listeners = new Set<(s: ChatState) => void>();
  private readonly observers = new Set<(e: AgUiEvent) => void>();

  private readonly client: AgUiClient;
  private readonly store: SessionStore;
  private readonly newId: () => string;

  constructor(client: AgUiClient, store: SessionStore, newId: () => string) {
    this.client = client;
    this.store = store;
    this.newId = newId;
  }

  get snapshot(): ChatState {
    return this.state;
  }

  subscribe(fn: (s: ChatState) => void): () => void {
    this.listeners.add(fn);
    return () => this.listeners.delete(fn);
  }

  /** Watch every AG-UI event this controller applies, in order, after the chat state has taken it. */
  observe(fn: (e: AgUiEvent) => void): () => void {
    this.observers.add(fn);
    return () => this.observers.delete(fn);
  }

  private apply(event: AgUiEvent): void {
    this.state = reduce(this.state, event);
    if (event.type === "RUN_STARTED" || event.type === "RUN_FINISHED") {
      const { threadId, runId, pending } = this.state;
      if (threadId !== null && runId !== null) this.store.save({ threadId, runId, pending: pending !== null });
    }
    this.listeners.forEach((l) => l(this.state));
    this.observers.forEach((o) => o(event));
  }

  private async consume(stream: Promise<AsyncGenerator<AgUiEvent>>): Promise<void> {
    try {
      for await (const e of await stream) this.apply(e);
    } catch (err) {
      this.apply({ type: "RUN_ERROR", message: err instanceof Error ? err.message : "Connection lost" });
    }
  }

  async send(text: string): Promise<void> {
    const threadId = this.state.threadId ?? this.newId();
    const user = { id: this.newId(), role: "user" as const, content: text };
    // Like any AG-UI client: send the recent conversation, so a short reply to a question
    // ("go ahead") is read in context. The server treats it as data for routing only.
    const earlier = this.state.messages.filter((m) => m.content.trim() !== "").slice(-HISTORY_TURNS);
    this.state = { ...this.state, threadId, messages: [...this.state.messages, user] };
    await this.consume(this.client.send(threadId, this.newId(), [...earlier, user]));
  }

  private async resume(payload: ResumePayload): Promise<void> {
    const { threadId, runId } = this.state;
    if (threadId === null || runId === null || this.state.pending === null) return;
    await this.consume(this.client.resume(threadId, runId, payload));
  }

  answer(q: QuestionInterrupt, answer: Record<string, string | number | boolean>): Promise<void> {
    return this.resume(answerPayload(q, answer));
  }
  approve(a: ApprovalInterrupt): Promise<void> {
    return this.resume(approvePayload(a));
  }
  reject(a: ApprovalInterrupt): Promise<void> {
    return this.resume(rejectPayload(a));
  }
  edit(a: ApprovalInterrupt, recipient: string, args: Record<string, string>): Promise<void> {
    return this.resume(editPayload(a, recipient, args));
  }

  /** After a reload: load saved steps first, then reconnect the stream (architecture section 10). */
  async restore(): Promise<void> {
    let saved: SavedSession | null;
    try {
      saved = this.store.load();
    } catch (err) {
      this.apply({ type: "RUN_ERROR", message: err instanceof Error ? err.message : "Saved session is unreadable." });
      return;
    }
    if (saved === null) return;
    this.state = { ...this.state, threadId: saved.threadId, runId: saved.runId };
    try {
      const { steps } = await this.client.history(saved.runId);
      this.state = withSteps(this.state, steps);
      this.listeners.forEach((l) => l(this.state));
    } catch (err) {
      this.apply({ type: "RUN_ERROR", message: err instanceof Error ? err.message : "History unavailable" });
    }
    if (saved.pending) await this.consume(this.client.reconnect(saved.threadId, saved.runId));
  }
}
