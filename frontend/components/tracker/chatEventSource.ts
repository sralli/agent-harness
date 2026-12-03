import type { RunHistoryView, TrackerEvent } from "./model";
import type { TrackerSource } from "./controller";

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

  constructor(load: (runId: string) => Promise<RunHistoryView>, observe: (fn: (e: TrackerEvent) => void) => () => void) {
    this.load = load;
    this.observe = observe;
  }

  history(runId: string): Promise<RunHistoryView> {
    this.watch(runId);
    return this.load(runId);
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
