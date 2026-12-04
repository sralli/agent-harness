"use client";
import { useEffect, useState } from "react";
import { nextCut, revealed, wordDelay } from "./smoothText";

/**
 * The text of a streaming message, shown one word at a time. The store may hold more than is shown;
 * the shown length catches up at a pace set by how much waits. `animate` false shows everything.
 * Under reduced motion the whole text shows at once.
 */
export function useSmoothStreamText(target: string, animate: boolean): string {
  const [shown, setShown] = useState(animate ? 0 : target.length);
  const reduced = typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches === true;
  const instant = !animate || reduced;
  useEffect(() => {
    if (instant || shown >= target.length) return;
    const id = window.setTimeout(() => setShown((n) => nextCut(target, n)), wordDelay(target.length - shown));
    return () => window.clearTimeout(id);
  }, [instant, shown, target]);
  return instant ? target : revealed(target, shown);
}
