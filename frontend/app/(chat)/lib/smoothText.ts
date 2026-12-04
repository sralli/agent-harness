// Pure rules for the word-by-word reveal. The hook in `useSmoothStreamText` only keeps the clock.

export const WORD_MS = 55; // one word per beat while the text is short of the reader
export const FAST_WORD_MS = 18; // when more than BACKLOG characters wait
export const BACKLOG = 400;

/** How long to wait before the next word, from how many characters are still waiting. */
export function wordDelay(waiting: number): number {
  return waiting > BACKLOG ? FAST_WORD_MS : WORD_MS;
}

/** The length of `target` after revealing one more word from `shown` characters on; the whole word and the space after it. */
export function nextCut(target: string, shown: number): number {
  if (shown >= target.length) return target.length;
  const rest = target.slice(shown);
  const m = /^\s*\S+\s*/.exec(rest);
  if (m === null) return target.length;
  const cut = shown + m[0].length;
  // a word cut off by the end of what has arrived is held back until its end (or the end of the stream) shows
  return cut >= target.length && !/\s$/.test(target) ? target.length : cut;
}

/** What to show now: the revealed prefix. A target that is no longer an extension of what was shown (a new message) restarts. */
export function revealed(target: string, shown: number): string {
  return target.slice(0, Math.min(shown, target.length));
}
