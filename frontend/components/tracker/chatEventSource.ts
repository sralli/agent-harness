import type { RunHistoryView, TrackerEvent } from "./model";
import type { TrackerSource } from "./controller";

/**
 * Feeds the tracker from the chat's own AG-UI stream: history comes from GET /runs/{id}/history,
 * live events from whatever `observe` watches (the chat controller). The chat already holds the one
 * stream for the run, so the tracker opens no second connection; `runId` selects history only.
 */
export class ChatEventSource implements TrackerSource {
  private readonly load: (runId: string) => Promise<RunHistoryView>;
  private readonly observe: (fn: (e: TrackerEvent) => void) => () => void;

  constructor(load: (runId: string) => Promise<RunHistoryView>, observe: (fn: (e: TrackerEvent) => void) => () => void) {
    this.load = load;
    this.observe = observe;
  }

  history(runId: string): Promise<RunHistoryView> {
    return this.load(runId);
  }

  subscribe(_runId: string, onEvent: (e: TrackerEvent) => void): () => void {
    return this.observe(onEvent);
  }
}
