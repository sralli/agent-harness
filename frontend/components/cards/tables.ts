// View-models for the table cards. A missing value is shown as "Unknown", never blank or 0 (AGENTS.md).
export interface SourceChip { id: string; sourceId: string; label: string; research: boolean } // research: from a research run, not a patent source
export type Cell = { state: "known"; text: string; sourceId?: string; chips?: SourceChip[]; items?: string[] } | { state: "unknown" } | { state: "unverified" };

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

/** A source ref in words: `notes/INV-1-self-calibration v2` is "INV-1 notes v2" and `SYN-US-4100001@34e0dd62` is "Publication SYN-US-4100001". Anything else stays as it came. */
export function friendlyRef(label: string): string {
  const notes = /^notes\/(INV-\d+)[^ ]* v(\d+)$/.exec(label);
  if (notes) return `${notes[1]} notes v${notes[2]}`;
  const pub = /^(SYN-[A-Z]{2}-\d+)@[0-9a-f]+$/.exec(label);
  return pub ? `Publication ${pub[1]}` : label;
}

export type ChipAction = { kind: "artifact"; id: string; version: number | null } | { kind: "why"; ids: string[] };
export interface ChipView { label: string; action: ChipAction }

/**
 * What a chip shows and does. A research chip (`id@version`) opens that artifact at that version and
 * carries the artifact's name when `nameOf` knows it; any other chip opens the Why panel on its source.
 */
export function chipView(c: SourceChip, nameOf?: (id: string, version: number) => string | null): ChipView {
  const at = c.id.lastIndexOf("@");
  const version = at >= 0 && /^\d+$/.test(c.id.slice(at + 1)) ? Number(c.id.slice(at + 1)) : null;
  if (!c.research || version === null) return { label: friendlyRef(c.label), action: { kind: "why", ids: [c.sourceId] } };
  const name = nameOf?.(c.sourceId, version) ?? null;
  return { label: name === null ? friendlyRef(c.label) : `${name} v${version}`, action: { kind: "artifact", id: c.sourceId, version } };
}

/** Every source chip in a row, in column order: what the row's recommendation rests on. */
export function rowChips(row: TableData["rows"][number]): SourceChip[] {
  return row.cells.flatMap((c) => (c.state === "known" && c.chips ? c.chips : []));
}
