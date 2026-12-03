import type { AgUiEvent, ChatMessage, Interrupt, StepSummary } from "./contract";

export interface ChatState {
  threadId: string | null;
  runId: string | null;
  running: boolean;
  agent: string | null; // shown as the badge
  messages: ChatMessage[];
  steps: StepSummary[];
  pending: Interrupt | null; // the paused question or approval, if any
  error: string | null;
}

export const initialState: ChatState = {
  threadId: null, runId: null, running: false, agent: null,
  messages: [], steps: [], pending: null, error: null,
};

/** Pure reducer: every AG-UI event maps to the next chat state. */
export function reduce(state: ChatState, event: AgUiEvent): ChatState {
  switch (event.type) {
    case "RUN_STARTED":
      return { ...state, threadId: event.threadId, runId: event.runId, running: true, pending: null, error: null };
    case "RUN_FINISHED":
      return { ...state, running: false, pending: event.outcome === "interrupt" ? (event.interrupt ?? null) : null };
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
      return { ...state, agent: event.snapshot.agent ?? state.agent };
    case "CUSTOM":
      return event.name === "agent.selected" && isAgentValue(event.value) ? { ...state, agent: event.value.agent } : state;
  }
}

function isAgentValue(v: unknown): v is { agent: string } {
  return typeof v === "object" && v !== null && typeof (v as { agent?: unknown }).agent === "string";
}
