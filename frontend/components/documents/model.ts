// View-models for documents: the cards under an answer, and a document's Markdown split so its [n] markers can point at the source list.

export interface DocCard {
  artifactId: string; version: number; title: string; description: string; docKind: string;
  subject: string | null; agent: string; status: string; filename: string; changed: boolean;
}

type Obj = Record<string, unknown>;
const isObj = (v: unknown): v is Obj => typeof v === "object" && v !== null && !Array.isArray(v);
const text = (v: unknown): string | null => (typeof v === "string" && v !== "" ? v : null);

/** A `document.ready` payload, accepted whole or not at all. */
export function parseDocCard(v: unknown): DocCard | null {
  if (!isObj(v) || typeof v.version !== "number") return null;
  const [artifactId, title, docKind, agent, status, filename] = [text(v.artifact_id), text(v.title), text(v.doc_kind), text(v.agent), text(v.status), text(v.filename)];
  if (artifactId === null || title === null || docKind === null || agent === null || status === null || filename === null) return null;
  return { artifactId, version: v.version, title, description: typeof v.description === "string" ? v.description : "", docKind, subject: text(v.subject), agent, status, filename, changed: v.changed === true };
}

/** The status a card shows: a change after the card was written marks that version stale, and the tracker already knows it. */
export function cardStatus(d: DocCard, staleRefs: Readonly<Record<string, string>>): string {
  return `${d.artifactId}@${d.version}` in staleRefs ? "stale" : d.status;
}

/** A new version of a document replaces its card; a new document is added in order. */
export function upsertDoc(list: DocCard[], card: DocCard): DocCard[] {
  const at = list.findIndex((d) => d.artifactId === card.artifactId);
  return at < 0 ? [...list, card] : list.map((d, i) => (i === at ? card : d));
}

export interface SourceRow { n: number; text: string }
export interface SplitDocument { body: string; sources: SourceRow[]; tail: string }

const SOURCES = /^## Sources\s*$/m;
const NEXT_H2 = /^## /m;

/** The text before "## Sources", the numbered source lines, and what follows the list. A document with no source list is all body. */
export function splitDocument(markdown: string): SplitDocument {
  const found = SOURCES.exec(markdown);
  if (found === null) return { body: markdown, sources: [], tail: "" };
  const after = markdown.slice(found.index + found[0].length);
  const next = NEXT_H2.exec(after);
  const list = next === null ? after : after.slice(0, next.index);
  const sources: SourceRow[] = [];
  for (const line of list.split("\n")) {
    const m = /^(\d+)\.\s+(.*)$/.exec(line.trim());
    if (m !== null) sources.push({ n: Number(m[1]), text: m[2] });
  }
  return { body: markdown.slice(0, found.index), sources, tail: next === null ? "" : after.slice(next.index) };
}

/** Each [n] that names a listed source becomes a link to `#source-n`; any other bracket stays as written. */
export function linkMarkers(body: string, known: ReadonlySet<number>): string {
  return body.replace(/\[(\d{1,3})\](?!\()/g, (all, n: string) => (known.has(Number(n)) ? `[\\[${n}\\]](#source-${n})` : all));
}

/** `#document-<id>@<version>`: a link from one document to another. */
export function documentTarget(href: string | undefined): { id: string; version: number } | null {
  const m = href === undefined ? null : /^#document-([\w-]+)@(\d{1,4})$/.exec(href);
  return m === null ? null : { id: m[1], version: Number(m[2]) };
}

export const sourceTarget = (href: string | undefined): number | null => {
  const m = href === undefined ? null : /^#source-(\d{1,3})$/.exec(href);
  return m === null ? null : Number(m[1]);
};

/** The file a person saves: the server names it, and so do the cards. */
export const downloadLabel = (d: DocCard): string => d.filename;

/** A document's saved content is a JSON header plus its Markdown; this is the Markdown, or null for any other shape. */
export function documentText(content: string): string | null {
  try {
    const parsed: unknown = JSON.parse(content);
    const md = isObj(parsed) ? parsed.markdown : undefined;
    return typeof md === "string" ? md : null;
  } catch { return null; }
}
