// Small typed stand-in for the WP02 endpoint (not merged yet). It records every request body
// and pauses a run on an interrupt until a resume arrives for the SAME runId.
import type { AgUiEvent, Interrupt, ResumePayload, RunAgentInput, StepSummary } from "../lib/contract";

export class MockEndpoint {
  readonly requests: RunAgentInput[] = [];
  readonly resumes: ResumePayload[] = [];
  private pausedRun: string | null = null;
  private log: AgUiEvent[] = []; // everything the run produced, replayed on reconnect
  steps: StepSummary[] = [{ step_id: "s1", seq: 1, phase: "scope", status: "done" }];

  private readonly interrupt: Interrupt;
  constructor(interrupt: Interrupt) {
    this.interrupt = interrupt;
  }

  readonly fetch = async (url: string, init?: RequestInit): Promise<Response> => {
    if (url.endsWith("/history")) return Response.json({ steps: this.steps });
    const input = JSON.parse(String(init?.body)) as RunAgentInput;
    this.requests.push(input);
    const resume = input.forwardedProps.command?.resume;
    let events: AgUiEvent[];
    if (resume) {
      if (this.pausedRun !== input.runId) return new Response("no paused run", { status: 409 });
      this.resumes.push(resume);
      this.pausedRun = null;
      events = [
        { type: "RUN_STARTED", threadId: input.threadId, runId: input.runId },
        ...text("m2", "Thanks, continuing."),
        { type: "RUN_FINISHED", threadId: input.threadId, runId: input.runId },
      ];
      this.log.push(...events);
    } else if (input.messages.length === 0) {
      // reconnect: replay history, and the pending interrupt if the run is still paused
      events = [
        { type: "RUN_STARTED", threadId: input.threadId, runId: input.runId },
        { type: "MESSAGES_SNAPSHOT", messages: [{ id: "u1", role: "user", content: "hi" }, { id: "m1", role: "assistant", content: "Which region?" }] },
        { type: "STATE_SNAPSHOT", snapshot: { agent: "research" } },
        this.pausedRun === input.runId
          ? { type: "RUN_FINISHED", threadId: input.threadId, runId: input.runId, outcome: "interrupt", interrupt: this.interrupt }
          : { type: "RUN_FINISHED", threadId: input.threadId, runId: input.runId },
      ];
    } else {
      this.pausedRun = input.runId;
      events = [
        { type: "RUN_STARTED", threadId: input.threadId, runId: input.runId },
        { type: "STATE_SNAPSHOT", snapshot: { agent: "research" } },
        ...text("m1", "Which region?"),
        { type: "RUN_FINISHED", threadId: input.threadId, runId: input.runId, outcome: "interrupt", interrupt: this.interrupt },
      ];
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
