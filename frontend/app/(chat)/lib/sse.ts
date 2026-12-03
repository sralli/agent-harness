import type { AgUiEvent } from "./contract";

const KNOWN = new Set([
  "RUN_STARTED", "RUN_FINISHED", "RUN_ERROR", "TEXT_MESSAGE_START", "TEXT_MESSAGE_CONTENT",
  "TEXT_MESSAGE_END", "MESSAGES_SNAPSHOT", "STATE_SNAPSHOT", "STATE_DELTA", "CUSTOM",
]);

/** Parse one SSE frame ("data: {...}") into an event; unknown event types are skipped. */
export function parseFrame(frame: string): AgUiEvent | null {
  const data = frame
    .split("\n")
    .filter((l) => l.startsWith("data:"))
    .map((l) => l.slice(5).trimStart())
    .join("\n");
  if (data === "") return null;
  const parsed: unknown = JSON.parse(data);
  if (typeof parsed !== "object" || parsed === null || !("type" in parsed)) return null;
  const type = (parsed as { type: unknown }).type;
  if (typeof type !== "string" || !KNOWN.has(type)) return null;
  return parsed as AgUiEvent;
}

export async function* readEvents(body: ReadableStream<Uint8Array>): AsyncGenerator<AgUiEvent> {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { done, value } = await reader.read();
    if (value) buffer += decoder.decode(value, { stream: true });
    let cut = buffer.indexOf("\n\n");
    while (cut !== -1) {
      const event = parseFrame(buffer.slice(0, cut));
      if (event) yield event;
      buffer = buffer.slice(cut + 2);
      cut = buffer.indexOf("\n\n");
    }
    if (done) break;
  }
  const tail = parseFrame(buffer);
  if (tail) yield tail;
}
