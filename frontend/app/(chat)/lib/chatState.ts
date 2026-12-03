import type { TableData } from "../../../components/cards/tables";
import { toInterrupt, type AgUiEvent, type ChatMessage, type Interrupt, type RunOutcome, type StepSummary } from "./contract";

export interface ChatState {
  threadId: string | null;
  runId: string | null;
  running: boolean;
  messages: ChatMessage[];
  steps: Record<string, StepSummary>; // the agent badge is read from these
  agent: string | null; // derived: the agent of the newest step
  pending: Interrupt | null; // the paused question or approval, if any
  error: string | null;
  competitors: TableData | null; // the competitor table card of the latest Research run
}

export const initialState: ChatState = {
  threadId: null, runId: null, running: false, agent: null,
  messages: [], steps: {}, pending: null, error: null, competitors: null,
};

/** Pure reducer: every AG-UI event maps to the next chat state. */
export function reduce(state: ChatState, event: AgUiEvent): ChatState {
  switch (event.type) {
    case "RUN_STARTED":
      return { ...state, threadId: event.threadId, runId: event.runId, running: true, pending: null, error: null };
    case "RUN_FINISHED":
      return finishRun(state, event.outcome);
    case "RUN_ERROR":
      return { ...state, running: false, error: event.message };
    case "TEXT_MESSAGE_START":
      return { ...state, messages: [...state.messages, { id: event.messageId, role: event.role, content: "" }] };
    case "TEXT_MESSAGE_CONTENT":
      return {
        ...state,
        messages: state.messages.map((m) => (m.id === event.messageId ? { ...m, content: m.content + event.delta } : m)),
      };
    case "TEXT_MESSAGE_END":
      return state;
    case "MESSAGES_SNAPSHOT":
      return { ...state, messages: event.messages };
    case "STATE_SNAPSHOT":
      return withSteps(state, event.snapshot.steps ?? {});
    case "STATE_DELTA": {
      const steps = { ...state.steps };
      for (const op of event.delta) {
        const id = op.path.startsWith("/steps/") ? op.path.slice("/steps/".length) : null;
        if (id === null) continue;
        if (op.op === "remove") delete steps[id];
        else steps[id] = op.value as StepSummary;
      }
      return withSteps(state, steps);
    }
    case "CUSTOM":
      return event.name === "table.competitors" ? { ...state, competitors: parseTable(event.value) } : state;
  }
}

function finishRun(state: ChatState, outcome: RunOutcome | undefined): ChatState {
  if (outcome?.type !== "interrupt") return { ...state, running: false, pending: null };
  const card = outcome.interrupts.length > 0 ? toInterrupt(outcome.interrupts[0]) : null;
  return card
    ? { ...state, running: false, pending: card }
    : { ...state, running: false, pending: null, error: "The agent asked for input this page cannot show." };
}

/** Replace the step map and re-derive the badge from the step with the highest seq. */
export function withSteps(state: ChatState, steps: Record<string, StepSummary>): ChatState {
  const newest = Object.values(steps).reduce<StepSummary | null>((a, s) => (a === null || s.seq > a.seq ? s : a), null);
  return { ...state, steps, agent: newest?.agent ?? state.agent };
}


/** Accept only a table whose rows carry one cell per column; anything else is dropped, not guessed. */
export function parseTable(v: unknown): TableData | null {
  if (typeof v !== "object" || v === null) return null;
  const t = v as { columns?: unknown; rows?: unknown };
  if (!Array.isArray(t.columns) || !t.columns.every((c) => typeof c === "string") || !Array.isArray(t.rows)) return null;
  const width = t.columns.length;
  for (const r of t.rows) {
    if (typeof r !== "object" || r === null) return null;
    const row = r as { key?: unknown; label?: unknown; cells?: unknown };
    if (typeof row.key !== "string" || typeof row.label !== "string" || !Array.isArray(row.cells) || row.cells.length !== width) return null;
  }
  return v as TableData;
}
