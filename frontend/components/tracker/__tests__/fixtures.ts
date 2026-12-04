// Fixture events shared by the REF11 tests: one research-shaped run with named outputs and calls.
import type { TrackerEvent } from "../model";

export const step = (id: string, seq: number, status: string, extra: Record<string, unknown> = {}) => ({
  step_id: id, seq, status, phase: "discover", agent: "research", skill: "find-competitors@1", label: "Found competitors", blocker: null,
  input_versions: [], outputs: [], next_action: "decide", code_hash: null, code_source: null, fallback_reason: null, parent_step_id: null, subtask_id: null,
  started_at: "2026-12-04T05:00:00Z", finished_at: "2026-12-04T05:00:01.100Z", ...extra,
});
export const delta = (s: { step_id: unknown }): TrackerEvent => ({ type: "STATE_DELTA", delta: [{ op: "add", path: `/steps/${String(s.step_id)}`, value: s }] });
export const custom = (name: string, value: Record<string, unknown>): TrackerEvent => ({ type: "CUSTOM", name, value });
export const call = (id: string, stepId: string | null, tool: string, outcome = "ok", args = ""): TrackerEvent =>
  custom("tool.call", { call_key: id, step_id: stepId, tool, outcome, args_summary: args });
export const saved = (id: string, version: number, kind: string, name: string, extra: Record<string, unknown> = {}): TrackerEvent =>
  custom("artifact.saved", { artifact_id: id, version, kind, name, detail: "", ...extra });
