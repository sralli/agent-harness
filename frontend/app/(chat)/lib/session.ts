import type { SavedSession } from "./controller";

/** Parse a stored session. Throws on anything that is not the current shape, so the page can say so. */
export function parseSession(raw: string): SavedSession {
  let v: unknown;
  try {
    v = JSON.parse(raw);
  } catch {
    throw new Error("Saved session is unreadable.");
  }
  const s = v as Partial<SavedSession> | null;
  if (typeof s?.threadId !== "string" || typeof s.runId !== "string" || typeof s.pending !== "boolean") {
    throw new Error("Saved session is unreadable.");
  }
  return { threadId: s.threadId, runId: s.runId, pending: s.pending };
}
