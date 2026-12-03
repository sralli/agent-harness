// Wire types for what WP11 expects from WP01 (auth) and WP02 (AG-UI endpoint).
// Neither package has landed, so these are ASSUMPTIONS taken from the FastAPI Users
// defaults and the AG-UI spec; the PR lists each one for the integrator to confirm.

export const ROUTES = {
  login: "/auth/jwt/login", // form-encoded username + password -> { access_token }
  register: "/auth/register", // JSON { email, password }
  agent: "/agent", // POST RunAgentInput, responds with an SSE stream of AG-UI events
  runHistory: (runId: string) => `/runs/${encodeURIComponent(runId)}/history`,
} as const;

export interface RunAgentInput {
  threadId: string;
  runId: string;
  messages: ChatMessage[];
  state: Record<string, unknown>;
  tools: never[];
  context: never[];
  // `command.resume` carries the answer to a paused interrupt (ag-ui-langgraph convention).
  forwardedProps: { command?: { resume: ResumePayload } };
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
  | { type: "RUN_FINISHED"; threadId: string; runId: string; outcome?: "interrupt"; interrupt?: Interrupt }
  | { type: "RUN_ERROR"; message: string }
  | { type: "TEXT_MESSAGE_START"; messageId: string; role: "assistant" }
  | { type: "TEXT_MESSAGE_CONTENT"; messageId: string; delta: string }
  | { type: "TEXT_MESSAGE_END"; messageId: string }
  | { type: "MESSAGES_SNAPSHOT"; messages: ChatMessage[] }
  | { type: "STATE_SNAPSHOT"; snapshot: { agent?: string } & Record<string, unknown> }
  | { type: "CUSTOM"; name: string; value: unknown };

export interface StepSummary {
  step_id: string;
  seq: number;
  phase: string;
  status: string;
}
export interface RunHistory {
  steps: StepSummary[];
}
