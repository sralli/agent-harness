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
