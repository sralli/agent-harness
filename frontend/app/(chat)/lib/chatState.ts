import { parseCapabilities, parseReport, type Capabilities, type Report } from "../../../components/report/model";
import { parseDocCard, upsertDoc, type DocCard } from "../../../components/documents/model";
import { parseTable, type TableData } from "../../../components/cards/tables";
import { emptyTracker, fromHistory, reduceTracker, type RunHistoryView, type TrackerEvent, type TrackerState } from "../../../components/tracker/model";
import { toInterrupt, type AgUiEvent, type ChatMessage, type Interrupt, type RawInterrupt, type RunOutcome, type StepSummary, type ThreadMessages } from "./contract";

/** One run as the chat shows it: its own tracker state, fed by the run's live events. */
export interface Turn {
  runId: string;
  userMessageId: string | null; // the message that started the run; a resumed run keeps the same turn
  tracker: TrackerState;
  messageIds: string[]; // assistant messages written during the run
  competitors: TableData | null; // the competitor table this run produced
  recommendations: TableData | null; // the recommendation table this run produced
  report: Report | null; // the run report this run produced
  documents: DocCard[]; // the documents this run wrote or rebuilt, one card each
  capabilities: Capabilities | null; // what the agents can do, sent with a clarifying reply
  stopped: boolean; // the person pressed Stop: the text so far stays and the run can be asked about again
}

export interface ChatState {
  threadId: string | null;
  runId: string | null;
  running: boolean;
  messages: ChatMessage[];
  steps: Record<string, StepSummary>; // the agent badge is read from these
  agent: string | null; // derived: the agent of the newest step
  pending: Interrupt | null; // the paused question or approval, if any
  error: string | null;
  turns: Turn[];
  streamingId: string | null; // the message whose words are still arriving
  answering: boolean; // an approval or question answer is being processed: it must finish, so Stop is hidden
}

export const initialState: ChatState = {
  threadId: null, runId: null, running: false, agent: null,
  messages: [], steps: {}, pending: null, error: null, turns: [], streamingId: null, answering: false,
};

/** Pure reducer: every AG-UI event maps to the next chat state. */
export function reduce(state: ChatState, event: AgUiEvent): ChatState {
  return reduceWith(state, event, true);
}

/** The same, for events the page reads while only asking how a run stands: they add no turn. */
export function reduceWith(state: ChatState, event: AgUiEvent, startsTurn: boolean): ChatState {
  return withTurn(reduceChat(state, event), event, startsTurn);
}

/** Feed the event to the tracker state of the run it belongs to, starting a turn on RUN_STARTED. */
function withTurn(state: ChatState, event: AgUiEvent, startsTurn: boolean): ChatState {
  // `startsTurn` is false when the page only asks how a stopped run stands: a fresh run id there is not a new exchange
  if (event.type === "RUN_STARTED" && !state.turns.some((t) => t.runId === event.runId)) {
    if (!startsTurn) return state;
    const lastUser = [...state.messages].reverse().find((m) => m.role === "user");
    const turn: Turn = { runId: event.runId, userMessageId: lastUser?.id ?? null, tracker: emptyTracker, messageIds: [], competitors: null, recommendations: null, report: null, documents: [], capabilities: null, stopped: false };
    return { ...state, turns: [...state.turns, turn] };
  }
  const current = state.turns.find((t) => t.runId === state.runId);
  if (current === undefined) return state;
  const messageIds = event.type === "TEXT_MESSAGE_START" ? [...current.messageIds, event.messageId] : current.messageIds;
  const tables = event.type === "CUSTOM" ? customOf(current, event.name, event.value) : current;
  const next = { ...tables, messageIds, tracker: reduceTracker(current.tracker, event as TrackerEvent) };
  return { ...state, turns: state.turns.map((t) => (t === current ? next : t)) };
}

/** A card event belongs to the run that sent it, so it renders inside that run's turn. */
function customOf(turn: Turn, name: string, value: unknown): Turn {
  switch (name) {
    case "table.competitors": return { ...turn, competitors: parseTable(value) };
    case "table.recommendations": return { ...turn, recommendations: parseTable(value) };
    case "report.ready": return { ...turn, report: parseReport(value) };
    case "document.ready": {
      const card = parseDocCard(value);
      return card === null ? turn : { ...turn, documents: upsertDoc(turn.documents, card) };
    }
    case "capabilities": return { ...turn, capabilities: parseCapabilities(value) };
    case "run.stopped": return { ...turn, stopped: true };
    default: return turn;
  }
}

function reduceChat(state: ChatState, event: AgUiEvent): ChatState {
  switch (event.type) {
    case "RUN_STARTED":
      return { ...state, threadId: event.threadId, runId: event.runId, running: true, error: null }; // an open card stays until the server's last event says otherwise
    case "RUN_FINISHED":
      return { ...finishRun(state, event.outcome), streamingId: null, answering: false };
    case "RUN_ERROR":
      return { ...state, running: false, error: event.message, streamingId: null, answering: false };
    case "TEXT_MESSAGE_START":
      return { ...state, streamingId: event.messageId, messages: [...state.messages, { id: event.messageId, role: event.role, content: "" }] };
    case "TEXT_MESSAGE_CONTENT":
      return {
        ...state,
        messages: state.messages.map((m) => (m.id === event.messageId ? { ...m, content: m.content + event.delta } : m)),
      };
    case "TEXT_MESSAGE_END":
      return state.streamingId === event.messageId ? { ...state, streamingId: null } : state;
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
      return state;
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

/** One user message with the run it started and the assistant messages that answered it. */
export interface Exchange {
  user: ChatMessage | null;
  turn: Turn | null;
  replies: ChatMessage[];
}

export function exchanges(state: ChatState): Exchange[] {
  const out: Exchange[] = [];
  for (const m of state.messages) {
    if (m.role === "user" || out.length === 0) {
      out.push({ user: m.role === "user" ? m : null, turn: state.turns.find((t) => t.userMessageId === m.id) ?? null, replies: m.role === "user" ? [] : [m] });
    } else {
      out[out.length - 1].replies.push(m);
    }
  }
  return out;
}

/** Both recheck buttons are off while a run streams or a question or approval is open, so `/recheck`
 * never runs as the answer to an old card. */
export const recheckOff = (state: ChatState): boolean => state.running || state.pending !== null;

// ---- A stored chat, shown again ----------------------------------------------------

const STORED = new Set(["TEXT_MESSAGE_START", "TEXT_MESSAGE_CONTENT", "TEXT_MESSAGE_END", "CUSTOM", "RUN_ERROR"]);

/** One stored item: an AG-UI event, or a typed answer the person sent to an open question. Anything else is skipped. */
function storedItem(raw: unknown): AgUiEvent | { type: "USER_MESSAGE"; id: string; content: string } | null {
  if (typeof raw !== "object" || raw === null) return null;
  const o = raw as { type?: unknown; id?: unknown; content?: unknown };
  if (o.type === "USER_MESSAGE") return typeof o.id === "string" && typeof o.content === "string" ? { type: "USER_MESSAGE", id: o.id, content: o.content } : null;
  return typeof o.type === "string" && STORED.has(o.type) ? (raw as AgUiEvent) : null;
}

/**
 * Rebuild the chat from what the server stored: each turn goes through the same reducer the live
 * stream uses, so a reloaded or switched-to chat draws the same cards. `histories[i]` is the run's
 * saved records (outputs, tool calls, steps) for the turn's own tracker; the open card, if any, is
 * the last event, exactly as a live run ends when it pauses.
 */
export function replayThread(threadId: string, data: ThreadMessages, histories: (RunHistoryView | null)[]): ChatState {
  let s: ChatState = { ...initialState, threadId };
  data.turns.forEach((turn, i) => {
    s = { ...s, messages: [...s.messages, { id: turn.user.id, role: "user", content: turn.user.text }] };
    s = reduce(s, { type: "RUN_STARTED", threadId, runId: turn.run_id });
    const history = histories[i];
    if (history) s = withTracker(s, turn.run_id, fromHistory(history));
    for (const raw of turn.events) {
      const item = storedItem(raw);
      if (item === null) continue;
      s = item.type === "USER_MESSAGE" ? { ...s, messages: [...s.messages, { id: item.id, role: "user", content: item.content }] } : reduce(s, item);
    }
    s = reduce(s, { type: "RUN_FINISHED", threadId, runId: turn.run_id, outcome: { type: "success" } });
  });
  if (data.pending) s = reopenCard(s, threadId, data.pending);
  return s;
}

function withTracker(state: ChatState, runId: string, tracker: TrackerState): ChatState {
  return { ...state, turns: state.turns.map((t) => (t.runId === runId ? { ...t, tracker } : t)) };
}

/** The open question or approval, shown as RUN_FINISHED shows it, so the person answers it as usual. */
function reopenCard(state: ChatState, threadId: string, card: RawInterrupt): ChatState {
  const runId = typeof card.metadata?.run_id === "string" ? card.metadata.run_id : state.runId;
  if (runId === null) return state;
  const started = reduceWith(state, { type: "RUN_STARTED", threadId, runId }, false); // the run's turn exists already
  return reduce(started, { type: "RUN_FINISHED", threadId, runId, outcome: { type: "interrupt", interrupts: [card] } });
}
