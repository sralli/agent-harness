// View-models for the table cards. A missing value is shown as "Unknown", never blank or 0 (AGENTS.md).
export type Cell = { state: "known"; text: string; sourceId?: string } | { state: "unknown" } | { state: "unverified" };

export interface TableData {
  columns: string[];
  rows: { key: string; label: string; cells: Cell[] }[];
}

export function cellText(c: Cell): string {
  return c.state === "known" ? c.text : c.state === "unknown" ? "Unknown" : "Unverified";
}
