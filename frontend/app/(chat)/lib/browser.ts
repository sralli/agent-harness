import type { SessionStore } from "./controller";
import { parseSession } from "./session";

export const API_BASE = process.env.NEXT_PUBLIC_API_URL ?? "";
const TOKEN_KEY = "harness.token";
const SESSION_KEY = "harness.session";

export const getToken = (): string | null => (typeof window === "undefined" ? null : window.localStorage.getItem(TOKEN_KEY));
export const setToken = (t: string): void => window.localStorage.setItem(TOKEN_KEY, t);

export const sessionStore: SessionStore = {
  load() {
    const raw = window.localStorage.getItem(SESSION_KEY);
    return raw === null ? null : parseSession(raw);
  },
  save(v) {
    window.localStorage.setItem(SESSION_KEY, JSON.stringify(v));
  },
};

/** Save text as a file through the browser: a temporary link to a Blob, clicked once. */
export function saveText(name: string, text: string): void {
  const url = URL.createObjectURL(new Blob([text], { type: "text/markdown;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10_000); // some browsers read the Blob after click() returns
}
