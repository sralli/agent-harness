import { emptyTracker, fromHistory, reduceTracker, type RunHistoryView, type TrackerEvent, type TrackerState } from "./model";

export interface TrackerSource {
  /** GET /runs/{id}/history */
  history(runId: string): Promise<RunHistoryView>;
  /** Live AG-UI events for the run; returns the unsubscribe function. */
  subscribe(runId: string, onEvent: (e: TrackerEvent) => void): () => void;
}

/** Owns the tracker state. Loads history first, then subscribes (architecture section 10). */
export class TrackerController {
  private state: TrackerState = emptyTracker;
  private readonly listeners = new Set<(s: TrackerState) => void>();
  private off: (() => void) | null = null;
  private generation = 0; // bumped by every start and stop, so a stale history load cannot subscribe
  private readonly source: TrackerSource;

  constructor(source: TrackerSource) {
    this.source = source;
  }

  get snapshot(): TrackerState {
    return this.state;
  }

  subscribe(fn: (s: TrackerState) => void): () => void {
    this.listeners.add(fn);
    return () => this.listeners.delete(fn);
  }

  private set(next: TrackerState): void {
    this.state = next;
    this.listeners.forEach((l) => l(next));
  }

  /** Start tracking a run. A failed history load is reported in `error`; live events still flow. */
  async start(runId: string): Promise<void> {
    this.stop();
    const mine = this.generation;
    this.state = emptyTracker;
    try {
      const history = await this.source.history(runId);
      if (mine !== this.generation) return;
      this.set(fromHistory(history));
    } catch (err) {
      if (mine !== this.generation) return;
      this.set({ ...this.state, error: err instanceof Error ? err.message : "History unavailable" }); // a new object, so the view re-renders
    }
    this.off = this.source.subscribe(runId, (e) => this.set(reduceTracker(this.state, e)));
  }

  openClaim(id: string | null): void {
    this.set({ ...this.state, openClaim: id });
  }

  stop(): void {
    this.generation += 1;
    this.off?.();
    this.off = null;
  }
}
