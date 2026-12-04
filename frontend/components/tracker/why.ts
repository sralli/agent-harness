// What the Why? panel shows: a picked recommendation or source, else the opened claim, else the latest claim.
import { allClaims, whyFor, type Excerpt, type TrackerState } from "./model";

/** A recommendation row or a source chip the person clicked: the source ids behind it. */
export interface WhyPick { title: string; ids: string[] }

export interface WhyEntry { heading: string; excerpt: Excerpt | null; missing: string }
export type WhyView = { kind: "hint"; text: string } | { kind: "entries"; title: string; entries: WhyEntry[] };

export const WHY_HINT = "Click a source chip to see the excerpt it came from";
const NO_SOURCE_EXCERPT = "No excerpt was recorded for this source.";
const NO_CLAIM_EXCERPT = "Unverified: no excerpt was recorded.";

/** The first recorded excerpt of a source, matched on the id with or without its version. */
export function excerptOf(s: TrackerState, sourceId: string): Excerpt | null {
  const bare = sourceId.replace(/@\d+$/, "");
  for (const { claim } of allClaims(s)) if (claim.excerpt && (claim.excerpt.sourceId === sourceId || claim.excerpt.sourceId === bare)) return claim.excerpt;
  return null;
}

export function whyView(s: TrackerState, pick: WhyPick | null): WhyView {
  if (pick !== null) {
    return { kind: "entries", title: pick.title, entries: pick.ids.map((id) => ({ heading: id, excerpt: excerptOf(s, id), missing: NO_SOURCE_EXCERPT })) };
  }
  if (s.openClaim !== null) {
    const w = whyFor(s, s.openClaim);
    if (w !== null) return { kind: "entries", title: "Claim", entries: [{ heading: w.claim.text, excerpt: w.claim.excerpt, missing: NO_CLAIM_EXCERPT }] };
  }
  const claims = allClaims(s);
  const latest = [...claims].reverse().find((c) => c.claim.excerpt !== null) ?? claims.at(-1);
  if (latest === undefined) return { kind: "hint", text: WHY_HINT };
  return { kind: "entries", title: "Latest claim", entries: [{ heading: latest.claim.text, excerpt: latest.claim.excerpt, missing: NO_CLAIM_EXCERPT }] };
}
