// What each scenario card says, as plain data. The .tsx files draw it; tests read it here.
import { nameOfRef, outputs, type FieldCounts, type Ref, type TrackerState } from "../tracker/model";
import { blockedCalls, formStatuses, partialInfo } from "../tracker/views";
import type { ApprovalInterrupt } from "../../app/(chat)/lib/contract";

export interface NamedChip { key: string; name: string; version: number }
export interface ChipGroup { title: string; chips: NamedChip[] }

export type TurnCard =
  | { type: "change"; changes: { id: string; title: string }[]; groups: ChipGroup[]; questions: string[]; recheck: boolean }
  | { type: "changeResult"; summary: string; shortlistChanged: boolean; stillBlocked: NamedChip[] }
  | { type: "blocked"; key: string; tool: string; agent: string | null }
  | { type: "partial"; limit: boolean; saved: string[]; unverified: string[] }
  | { type: "resumed"; resumed: number; settled: number }
  | { type: "form"; key: string; name: string; counts: FieldCounts };

// The backend names every ref (labels.py); an approval ref carries the approval id, so it falls back to what it is.
const chips = (s: TrackerState, refs: Ref[]): NamedChip[] => refs.map((r) => ({ key: `${r.id}@${r.version}`, name: nameOfRef(s, r), version: r.version }));

export type RecheckShown = "button" | "rechecked" | "none";

/** The change card offers the recheck while work is stale (the inspector's rule), and says "Rechecked" once a recheck has run and nothing is stale. */
export function recheckShown(offered: boolean, stale: boolean, rechecked: boolean): RecheckShown {
  if (!offered) return "none";
  if (stale) return "button";
  return rechecked ? "rechecked" : "none";
}

/** How many chips a group shows before "+N more". */
export const CHIPS_SHOWN = 6;

export function splitChips(chips: NamedChip[], all: boolean): { shown: NamedChip[]; extra: number } {
  const shown = all ? chips : chips.slice(0, CHIPS_SHOWN);
  return { shown, extra: chips.length - shown.length };
}

/** The cards one run earns, in the order a person needs them. */
export function turnCards(s: TrackerState): TurnCard[] {
  const cards: TurnCard[] = [];
  if (s.change !== null) {
    const c = s.change;
    // `blocked` is part of `rerun` in the payload; a chip shows once, under blocked.
    const blockedKeys = new Set(c.blocked.map((r) => `${r.id}@${r.version}`));
    const groups: ChipGroup[] = [
      { title: "To run again", chips: chips(s, c.rerun.filter((r) => !blockedKeys.has(`${r.id}@${r.version}`))) },
      { title: "Blocked for counsel", chips: chips(s, c.blocked) },
      { title: "Kept as is", chips: chips(s, c.kept) },
      { title: "Approvals cancelled", chips: chips(s, c.approvalsCancelled) },
    ].filter((g) => g.chips.length > 0); // empty groups are left out
    cards.push({ type: "change", changes: c.changes, groups, questions: c.counselQuestions, recheck: c.recheckAvailable });
  }
  if (s.changeResult !== null) {
    cards.push({ type: "changeResult", summary: s.changeResult.summary, shortlistChanged: s.changeResult.shortlistChanged, stillBlocked: chips(s, s.changeResult.stillBlocked) });
  }
  for (const b of blockedCalls(s)) cards.push({ type: "blocked", key: b.callId, tool: b.tool, agent: b.agent });
  const partial = partialInfo(s);
  if (partial !== null) cards.push({ type: "partial", ...partial });
  if (s.recovery !== null && !s.recovery.running && s.recovery.resumed.length > 0) {
    cards.push({ type: "resumed", resumed: s.recovery.resumed.length, settled: s.recovery.settled.length });
  }
  for (const f of formStatuses(s)) cards.push({ type: "form", key: f.id, name: f.name, counts: f.counts });
  return cards;
}

/** The change card and the recheck result card carry the whole story, so the reply that says the same is left out. */
export const replacesReply = (cards: TurnCard[]): boolean => cards.some((c) => c.type === "change" || c.type === "changeResult");

/** The document and the work behind it, named for the approval card. */
export function approvalFacts(s: TrackerState, a: ApprovalInterrupt): { document: string; builtFrom: string[] } {
  const made = outputs(s).find((g) => g.id === a.packetId)?.latest;
  const info = s.saved[`${a.packetId}@${a.packetVersion}`];
  const names = info?.madeFrom.length ? info.madeFrom.map((m) => m.name) : (made?.madeFrom.map((m) => m.name) ?? []);
  return { document: info?.name ?? made?.name ?? a.packetId, builtFrom: names };
}
