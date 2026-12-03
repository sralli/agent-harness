// Wire types for what WP11 reads from WP01 (auth, PR #10) and WP02 (AG-UI endpoint, PR #11).
// Routes and event shapes follow those PRs. The card fields inside an interrupt's `metadata`
// are NOT fixed by either PR (they come from WP12/WP14); see `toInterrupt` and the WP11 PR.

export const ROUTES = {
  login: "/auth/login", // form-encoded username + password -> { access_token }
  register: "/auth/register", // JSON { email, password }
  agent: "/agui", // POST RunAgentInput, responds with an SSE stream of AG-UI events
  runHistory: (runId: string) => `/runs/${encodeURIComponent(runId)}/history`,
} as const;

export interface RunAgentInput {
  threadId: string;
  runId: string;
  messages: ChatMessage[];
  state: Record<string, unknown>;
  tools: never[];
  context: never[];
  // Answers to paused interrupts, matched by interrupt id (AG-UI RunAgentInput.resume).
  resume?: { interruptId: string; status: "resolved" | "cancelled"; payload: ResumePayload }[];
  forwardedProps: Record<string, never>;
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
}

// ---- Interrupts (RUN_FINISHED with outcome "interrupt") ----------------------------

export interface QuestionInterrupt {
  id: string;
  type: "question";
  question: string;
  responseSchema: JsonSchemaObject;
}

export interface ApprovalInterrupt {
  id: string;
  type: "approval";
  approvalId: string;
  fingerprint: string;
  tool: string;
  recipient: string;
  packetId: string;
  packetVersion: number;
  args: Record<string, string>;
}

export type Interrupt = QuestionInterrupt | ApprovalInterrupt;

export interface JsonSchemaProperty {
  type: "string" | "number" | "integer" | "boolean";
  title?: string;
  enum?: string[];
}
export interface JsonSchemaObject {
  type: "object";
  properties: Record<string, JsonSchemaProperty>;
  required?: string[];
}

/**
 * Turn a server interrupt into a card. Card fields are read from `metadata` (snake_case, as the
 * Python side writes them). Returns null when required fields are missing; the UI then shows an
 * error rather than a card with guessed values.
 */
export function toInterrupt(raw: RawInterrupt): Interrupt | null {
  const m = raw.metadata ?? {};
  const str = (k: string): string | null => (typeof m[k] === "string" ? (m[k] as string) : null);
  if (raw.reason === "question") {
    const schema = m.response_schema;
    if (typeof schema !== "object" || schema === null || raw.message == null) return null;
    return { id: raw.id, type: "question", question: raw.message, responseSchema: schema as JsonSchemaObject };
  }
  if (raw.reason === "approval") {
    const [approvalId, fingerprint, tool, recipient, packetId] = ["approval_id", "fingerprint", "tool", "recipient", "packet_id"].map(str);
    const version = m.packet_version;
    const args = m.args;
    if (!approvalId || !fingerprint || !tool || !recipient || !packetId || typeof version !== "number") return null;
    return { id: raw.id, type: "approval", approvalId, fingerprint, tool, recipient, packetId, packetVersion: version, args: (args ?? {}) as Record<string, string> };
  }
  return null;
}

// ---- Resume payloads (what we send back) -------------------------------------------

export type ResumePayload =
  | { kind: "answer"; interruptId: string; answer: Record<string, string | number | boolean> }
  | {
      kind: "approval";
      interruptId: string;
      approvalId: string;
      fingerprint: string;
      decision: "approve" | "reject" | "edit";
      editedArgs?: { recipient: string; args: Record<string, string> };
    };

// ---- AG-UI events we read -----------------------------------------------------------

export type AgUiEvent =
  | { type: "RUN_STARTED"; threadId: string; runId: string }
  | { type: "RUN_FINISHED"; threadId: string; runId: string; outcome?: RunOutcome }
  | { type: "RUN_ERROR"; message: string }
  | { type: "TEXT_MESSAGE_START"; messageId: string; role: "assistant" }
  | { type: "TEXT_MESSAGE_CONTENT"; messageId: string; delta: string }
  | { type: "TEXT_MESSAGE_END"; messageId: string }
  | { type: "MESSAGES_SNAPSHOT"; messages: ChatMessage[] }
  | { type: "STATE_SNAPSHOT"; snapshot: { steps?: Record<string, StepSummary> } }
  | { type: "STATE_DELTA"; delta: { op: "add" | "replace" | "remove"; path: string; value?: unknown }[] }
  | { type: "CUSTOM"; name: string; value: unknown };

export interface RawInterrupt {
  id: string;
  reason: string;
  message?: string | null;
  metadata?: Record<string, unknown>;
}
export type RunOutcome = { type: "success" } | { type: "interrupt"; interrupts: RawInterrupt[] };

export interface StepSummary {
  step_id: string;
  seq: number;
  phase: string;
  status: string;
  agent: string;
}
// GET /runs/{id}/history: same shape as STATE_SNAPSHOT.snapshot (steps keyed by step id).
export interface RunHistory {
  run_id: string;
  steps: Record<string, StepSummary>;
}
