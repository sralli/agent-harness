/** Record ids a person reads as one word: SYN-FAM-D, SYN-US-4100001, INV-1. A table must not break one at its hyphens. */
const ID = /\b(?:SYN-[A-Z]{2,3}-[A-Z0-9]+|INV-\d+)\b/g;

export interface IdRun { text: string; id: boolean }

export function splitIds(text: string): IdRun[] {
  const runs: IdRun[] = [];
  let at = 0;
  for (const m of text.matchAll(ID)) {
    if (m.index > at) runs.push({ text: text.slice(at, m.index), id: false });
    runs.push({ text: m[0], id: true });
    at = m.index + m[0].length;
  }
  if (at < text.length) runs.push({ text: text.slice(at), id: false });
  return runs;
}
