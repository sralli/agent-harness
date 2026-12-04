import type { RunHistoryView, TrackerEvent } from "./model";
import type { TrackerSource } from "./controller";

const RETRIES = 8;

/**
 * Feeds the tracker from the chat's own AG-UI stream: history comes from GET /runs/{id}/history,
 * live events from whatever `observe` watches (the chat controller). The chat already holds the one
 * stream for the run and does not replay it, so watching starts when history is requested; events
 * that arrive while history loads are buffered and handed over, in order, when the tracker
 * subscribes. Events of a different run (after a RUN_STARTED with another id) are dropped.
 */
export class ChatEventSource implements TrackerSource {
  private readonly load: (runId: string) => Promise<RunHistoryView>;
  private readonly observe: (fn: (e: TrackerEvent) => void) => () => void;
  private off: (() => void) | null = null;
  private buffer: TrackerEvent[] = [];
  private sink: ((e: TrackerEvent) => void) | null = null;
  private inRun = true;

  private readonly wait: (ms: number) => Promise<void>;

  constructor(
    load: (runId: string) => Promise<RunHistoryView>,
    observe: (fn: (e: TrackerEvent) => void) => () => void,
    wait: (ms: number) => Promise<void> = (ms) => new Promise((r) => setTimeout(r, ms)),
  ) {
    this.load = load;
    this.observe = observe;
    this.wait = wait;
  }

  /**
   * The client asks for history at RUN_STARTED, before the server has written the run row, so a
   * 404 while the stream is still live means "not yet": retry with a short backoff. When the
   * attempts run out (a reply that made no run) the last 404 reads as an empty history.
   */
  async history(runId: string): Promise<RunHistoryView> {
    this.watch(runId);
    const mine = this.off;
    for (let attempt = 0; ; attempt += 1) {
      try {
        return await this.load(runId);
      } catch (err) {
        const missing = typeof err === "object" && err !== null && (err as { status?: unknown }).status === 404;
        if (!missing) throw err;
        if (mine !== this.off || attempt >= RETRIES) return { steps: {} };
        await this.wait(Math.min(200 * 2 ** attempt, 1500));
      }
    }
  }

  subscribe(runId: string, onEvent: (e: TrackerEvent) => void): () => void {
    if (this.off === null) this.watch(runId);
    this.buffer.forEach(onEvent);
    this.buffer = [];
    this.sink = onEvent;
    return () => this.unwatch();
  }

  private watch(runId: string): void {
    this.unwatch();
    this.inRun = true;
    this.off = this.observe((e) => {
      if (e.type === "RUN_STARTED") this.inRun = "runId" in e && e.runId === runId;
      if (!this.inRun) return;
      if (this.sink) this.sink(e);
      else this.buffer.push(e);
    });
  }

  private unwatch(): void {
    this.off?.();
    this.off = null;
    this.sink = null;
    this.buffer = [];
  }
}
