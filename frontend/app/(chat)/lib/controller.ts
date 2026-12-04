import { AgUiClient } from "./client";
import { initialState, reduceWith, withSteps, type ChatState } from "./chatState";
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

export type FrameScheduler = (run: () => void) => void;

/** Owns the chat state; the React page subscribes to it. All server traffic goes through the client. */
export class ChatController {
  private state: ChatState = initialState;
  private readonly listeners = new Set<(s: ChatState) => void>();
  private readonly observers = new Set<(e: AgUiEvent) => void>();

  private readonly client: AgUiClient;
  private readonly store: SessionStore;
  private readonly newId: () => string;
  private readonly frame: FrameScheduler;
  private scheduled = false;
  private abort: AbortController | null = null;
  private startedRun: string | null = null; // the run of the request in flight, once the server has named it
  private terminal = false; // the stream of the request in flight ended with the server's own RUN_FINISHED or RUN_ERROR
  private inflight: Promise<void> | null = null;
  /** How long Stop waits for the server's closing events before it asks the server how the run stands. */
  stopWaitMs = 5000;

  /** `frame` runs a callback once per animation frame in the browser; the default runs it at once, which tests rely on. */
  constructor(client: AgUiClient, store: SessionStore, newId: () => string, frame: FrameScheduler = (run) => run()) {
    this.client = client;
    this.store = store;
    this.newId = newId;
    this.frame = frame;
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

  private apply(event: AgUiEvent, startsTurn = true): void {
    this.state = reduceWith(this.state, event, startsTurn);
    if (event.type === "RUN_STARTED") this.startedRun = event.runId;
    if (event.type === "RUN_FINISHED" || event.type === "RUN_ERROR") this.terminal = true;
    if (event.type === "RUN_STARTED" || event.type === "RUN_FINISHED") {
      const { threadId, runId, pending } = this.state;
      if (threadId !== null && runId !== null) this.store.save({ threadId, runId, pending: pending !== null });
    }
    this.notify();
    this.observers.forEach((o) => o(event));
  }

  /** The page redraws at most once per frame, however many words arrived; the state itself is always current. */
  private notify(): void {
    if (this.scheduled) return;
    this.scheduled = true;
    this.frame(() => {
      this.scheduled = false;
      this.listeners.forEach((l) => l(this.state));
    });
  }

  private consume(open: (signal: AbortSignal) => Promise<AsyncGenerator<AgUiEvent>>, startsTurn = true): Promise<void> {
    const abort = new AbortController();
    this.abort = abort;
    this.terminal = false;
    const work = (async () => {
      try {
        for await (const e of await open(abort.signal)) this.apply(e, startsTurn);
        // A stream that closes without the server's last event is a lost connection, not a finished run.
        if (!this.terminal && !abort.signal.aborted) this.apply({ type: "RUN_ERROR", message: "Connection lost" });
      } catch (err) {
        if (!abort.signal.aborted) this.apply({ type: "RUN_ERROR", message: err instanceof Error ? err.message : "Connection lost" });
      } finally {
        if (this.abort === abort) this.abort = null;
      }
    })();
    this.inflight = work;
    return work;
  }

  /**
   * Stop: ask the server to cancel the run, then keep reading. The server ends the stream with the
   * text so far, `run.stopped` and its own RUN_FINISHED, which carries any card that is still open,
   * so the page shows what the server holds. Only when that does not arrive in time does the page
   * leave the stream and ask the server how the run stands.
   */
  async stop(): Promise<void> {
    const { threadId } = this.state;
    if (!this.state.running || this.state.answering || threadId === null) return;
    const runId = this.startedRun;
    const ending = this.inflight;
    if (runId !== null) {
      await this.client.stop(runId).catch(() => undefined); // the closed connection stops the run too
      await Promise.race([...(ending === null ? [] : [ending]), new Promise<void>((r) => setTimeout(r, this.stopWaitMs))]);
      if (this.terminal) return;
    }
    this.abort?.abort();
    if (runId !== null) this.apply({ type: "CUSTOM", name: "run.stopped", value: { run_id: runId } });
    await this.consume(() => this.client.reconnect(threadId, runId ?? ""), false); // the server's closing event, with any open card; a fresh run id there adds no empty turn
  }

  async send(text: string): Promise<void> {
    const threadId = this.state.threadId ?? this.newId();
    const user = { id: this.newId(), role: "user" as const, content: text };
    // Like any AG-UI client: send the recent conversation, so a short reply to a question
    // ("go ahead") is read in context. The server treats it as data for routing only.
    const earlier = this.state.messages.filter((m) => m.content.trim() !== "").slice(-HISTORY_TURNS);
    this.startedRun = null;
    this.state = { ...this.state, threadId, running: true, error: null, messages: [...this.state.messages, user] };
    this.notify();
    await this.consume((signal) => this.client.send(threadId, this.newId(), [...earlier, user], signal));
  }

  private async resume(payload: ResumePayload): Promise<void> {
    const { threadId, runId } = this.state;
    if (threadId === null || runId === null || this.state.pending === null || this.state.answering) return;
    this.state = { ...this.state, answering: true }; // Stop hides until the server has taken the answer
    this.notify();
    await this.consume((signal) => this.client.resume(threadId, runId, payload, signal));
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
      this.notify();
    } catch (err) {
      this.apply({ type: "RUN_ERROR", message: err instanceof Error ? err.message : "History unavailable" });
    }
    if (saved.pending) await this.consume(() => this.client.reconnect(saved.threadId, saved.runId));
  }
}
