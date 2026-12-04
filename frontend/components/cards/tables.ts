// View-models for the table cards. A missing value is shown as "Unknown", never blank or 0 (AGENTS.md).
export type Cell = { state: "known"; text: string; sourceId?: string } | { state: "unknown" } | { state: "unverified" };

export interface TableData {
  columns: string[];
  rows: { key: string; label: string; cells: Cell[] }[];
}

export function cellText(c: Cell): string {
  return c.state === "known" ? c.text : c.state === "unknown" ? "Unknown" : "Unverified";
}

/** Accept only a table whose rows carry one cell per column; anything else is dropped, not guessed. */
export function parseTable(v: unknown): TableData | null {
  if (typeof v !== "object" || v === null) return null;
  const t = v as { columns?: unknown; rows?: unknown };
  if (!Array.isArray(t.columns) || !t.columns.every((c) => typeof c === "string") || !Array.isArray(t.rows)) return null;
  const width = t.columns.length;
  for (const r of t.rows) {
    if (typeof r !== "object" || r === null) return null;
    const row = r as { key?: unknown; label?: unknown; cells?: unknown };
    if (typeof row.key !== "string" || typeof row.label !== "string" || !Array.isArray(row.cells) || row.cells.length !== width) return null;
  }
  return v as TableData;
}
