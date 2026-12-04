import type { ArtifactDetail } from "../../../components/artifacts/open";
import { parseCapabilities, type Capabilities } from "../../../components/report/model";
import { ROUTES, type AgUiEvent, type ChatMessage, type RawThread, type ResumePayload, type RunAgentInput, type RunHistory, type ThreadMessages } from "./contract";
import { readEvents } from "./sse";

export type FetchLike = (input: string, init?: RequestInit) => Promise<Response>;

export class HttpError extends Error {
  readonly status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

/** Talks to the AG-UI endpoint. fetch and the token source are injected so tests need no network. */
export class AgUiClient {
  private readonly baseUrl: string;
  private readonly fetchFn: FetchLike;
  private readonly getToken: () => string | null;

  constructor(baseUrl: string, fetchFn: FetchLike, getToken: () => string | null) {
    this.baseUrl = baseUrl;
    this.fetchFn = fetchFn;
    this.getToken = getToken;
  }

  private headers(extra: Record<string, string> = {}): Record<string, string> {
    const token = this.getToken();
    return token ? { ...extra, Authorization: `Bearer ${token}` } : extra;
  }

  private async post(input: RunAgentInput, signal?: AbortSignal): Promise<AsyncGenerator<AgUiEvent>> {
    const res = await this.fetchFn(this.baseUrl + ROUTES.agent, {
      method: "POST",
      headers: this.headers({ "Content-Type": "application/json", Accept: "text/event-stream" }),
      body: JSON.stringify(input),
      signal,
    });
    if (!res.ok || !res.body) throw new HttpError(res.status, `agent request failed (${res.status})`);
    return readEvents(res.body);
  }

  /** Send a user message (the server resumes a pending interrupt or routes it). */
  send(threadId: string, runId: string, messages: ChatMessage[], signal?: AbortSignal): Promise<AsyncGenerator<AgUiEvent>> {
    return this.post({ threadId, runId, messages, state: {}, tools: [], context: [], forwardedProps: {} }, signal);
  }

  /** Answer a paused interrupt by its id. The server resumes the run it paused, never a new one. */
  resume(threadId: string, runId: string, payload: ResumePayload, signal?: AbortSignal): Promise<AsyncGenerator<AgUiEvent>> {
    const resume = [{ interruptId: payload.interruptId, status: "resolved" as const, payload }];
    return this.post({ threadId, runId, messages: [], state: {}, tools: [], context: [], resume, forwardedProps: {} }, signal);
  }

  /**
   * Reload while a card is open: an empty request with no resume. WP02 answers with the snapshot and
   * the open interrupt and runs nothing. Only call this when a card was pending, because on a thread
   * with no open interrupt the same request would start a new run.
   */
  reconnect(threadId: string, runId: string): Promise<AsyncGenerator<AgUiEvent>> {
    return this.post({ threadId, runId, messages: [], state: {}, tools: [], context: [], forwardedProps: {} });
  }

  /** Ask the server to cancel the run's work. The run keeps its saved steps and can be asked about again. */
  async stop(runId: string): Promise<void> {
    const res = await this.fetchFn(this.baseUrl + ROUTES.stop(runId), { method: "POST", headers: this.headers() });
    if (!res.ok && res.status !== 404) throw new HttpError(res.status, `stop failed (${res.status})`); // 404: the run already ended
  }

  async history(runId: string): Promise<RunHistory> {
    const res = await this.fetchFn(this.baseUrl + ROUTES.runHistory(runId), { headers: this.headers() });
    if (!res.ok) throw new HttpError(res.status, `history failed (${res.status})`);
    return (await res.json()) as RunHistory;
  }

  private async json<T>(path: string, what: string, init: RequestInit = {}): Promise<T> {
    const res = await this.fetchFn(this.baseUrl + path, { ...init, headers: this.headers(init.headers as Record<string, string> | undefined) });
    if (!res.ok) throw new HttpError(res.status, `${what} failed (${res.status})`);
    return (await res.json()) as T;
  }

  /** The signed-in person, for the sidebar's user menu. */
  me(): Promise<{ email: string }> {
    return this.json(ROUTES.me, "profile");
  }

  /** The person's chats, newest first. */
  threads(): Promise<RawThread[]> {
    return this.json(ROUTES.threads, "chats");
  }

  /** An empty chat, owned by the person before its first message. */
  createThread(): Promise<RawThread> {
    return this.json(ROUTES.threads, "new chat", { method: "POST" });
  }

  renameThread(id: string, title: string): Promise<RawThread> {
    return this.json(ROUTES.thread(id), "rename", { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ title }) });
  }

  /** Hide the chat from the person's list; its runs and outputs stay on the server. */
  async deleteThread(id: string): Promise<void> {
    const res = await this.fetchFn(this.baseUrl + ROUTES.thread(id), { method: "DELETE", headers: this.headers() });
    if (!res.ok) throw new HttpError(res.status, `delete failed (${res.status})`);
  }

  /** The whole conversation of a chat: turns with their cards, and the open card if any. A 404 means not yours or gone. */
  threadMessages(id: string): Promise<ThreadMessages> {
    return this.json(ROUTES.threadMessages(id), "chat");
  }

  /** What each registered agent can do, for the empty-chat welcome. */
  async agents(): Promise<Capabilities | null> {
    const res = await this.fetchFn(this.baseUrl + ROUTES.agents, { headers: this.headers() });
    if (!res.ok) throw new HttpError(res.status, `agents failed (${res.status})`);
    return parseCapabilities(await res.json());
  }

  /** One artifact version with its content, for the viewer. */
  async artifact(id: string, version: number | null): Promise<ArtifactDetail> {
    const res = await this.fetchFn(this.baseUrl + ROUTES.artifact(id, version), { headers: this.headers() });
    if (!res.ok) throw new HttpError(res.status, `artifact failed (${res.status})`);
    return (await res.json()) as ArtifactDetail;
  }

  /** A document as text, for Download. The server answers only its owner. */
  async download(id: string, version: number | null): Promise<string> {
    const res = await this.fetchFn(this.baseUrl + ROUTES.download(id, version), { headers: this.headers() });
    if (!res.ok) throw new HttpError(res.status, `download failed (${res.status})`);
    return res.text();
  }
}

export async function signIn(base: string, f: FetchLike, email: string, password: string): Promise<string> {
  const res = await f(base + ROUTES.login, {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({ username: email, password }).toString(),
  });
  if (!res.ok) throw new HttpError(res.status, "Sign-in failed. Check your email and password.");
  const body = (await res.json()) as { access_token?: unknown };
  if (typeof body.access_token !== "string" || body.access_token === "") throw new HttpError(res.status, "Sign-in failed. The server sent no token.");
  return body.access_token;
}

export async function signUp(base: string, f: FetchLike, email: string, password: string): Promise<void> {
  const res = await f(base + ROUTES.register, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password }),
  });
  if (!res.ok) throw new HttpError(res.status, "Sign-up failed. Try another email or a longer password.");
}
