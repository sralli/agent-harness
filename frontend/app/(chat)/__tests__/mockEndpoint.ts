// Typed stand-in for WP02 (PR #11), mirroring its service.py: POST /agui picks the run id itself,
// resumes a pending interrupt only when the request carries `resume` for that interrupt id, and a
// request with no message and no resume on a paused thread replays the snapshot and the open
// interrupt without running anything. History returns steps keyed by step id.
import type { AgUiEvent, RawInterrupt, ResumePayload, RunAgentInput, StepSummary } from "../lib/contract";

const SERVER_RUN = "run-from-server";

export class MockEndpoint {
  readonly requests: RunAgentInput[] = [];
  readonly resumes: ResumePayload[] = [];
  readonly urls: string[] = [];
  private paused = false;
  private readonly interrupt: RawInterrupt;
  steps: Record<string, StepSummary> = {
    s1: { step_id: "s1", seq: 1, phase: "scope", status: "done", agent: "research" },
  };

  constructor(interrupt: RawInterrupt) {
    this.interrupt = interrupt;
  }

  readonly fetch = async (url: string, init?: RequestInit): Promise<Response> => {
    this.urls.push(url);
    if (url.endsWith("/history")) return Response.json({ run_id: SERVER_RUN, steps: this.steps });
    const input = JSON.parse(String(init?.body)) as RunAgentInput;
    this.requests.push(input);
    // WP02 validates against ag-ui's RunAgentInput, where every resume entry needs a status.
    if (input.resume?.some((r) => r.status !== "resolved" && r.status !== "cancelled")) {
      return new Response("resume.0.status: Field required", { status: 422 });
    }
    const thread = input.threadId;
    const started: AgUiEvent = { type: "RUN_STARTED", threadId: thread, runId: SERVER_RUN };
    const snapshot: AgUiEvent = { type: "STATE_SNAPSHOT", snapshot: { steps: this.steps } };
    const interrupted: AgUiEvent = {
      type: "RUN_FINISHED", threadId: thread, runId: SERVER_RUN,
      outcome: { type: "interrupt", interrupts: [this.interrupt] },
    };
    let events: AgUiEvent[];
    const answer = input.resume?.find((r) => r.interruptId === this.interrupt.id);
    if (this.paused && answer) {
      this.resumes.push(answer.payload);
      this.paused = false;
      events = [started, snapshot, ...text("m2", "Thanks, continuing."),
        { type: "RUN_FINISHED", threadId: thread, runId: SERVER_RUN, outcome: { type: "success" } }];
    } else if (this.paused && input.messages.length === 0) {
      events = [started, snapshot, interrupted]; // reconnect: nothing runs
    } else {
      this.paused = true;
      events = [started, snapshot, ...text("m1", "Which region?"), interrupted];
    }
    const body = events.map((e) => `data: ${JSON.stringify(e)}\n\n`).join("");
    return new Response(body, { status: 200, headers: { "Content-Type": "text/event-stream" } });
  };
}

function text(id: string, content: string): AgUiEvent[] {
  return [
    { type: "TEXT_MESSAGE_START", messageId: id, role: "assistant" },
    { type: "TEXT_MESSAGE_CONTENT", messageId: id, delta: content.slice(0, 5) },
    { type: "TEXT_MESSAGE_CONTENT", messageId: id, delta: content.slice(5) },
    { type: "TEXT_MESSAGE_END", messageId: id },
  ];
}
