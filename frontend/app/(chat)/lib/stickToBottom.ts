// The follow rules for a chat that grows downward, as pure functions over scroll geometry.

export const HIDE_BELOW = 24; // px from the bottom: close enough to count as at the bottom
export const SHOW_ABOVE = 96; // px from the bottom: far enough that "scroll to latest" shows

export interface Geometry { scrollTop: number; scrollHeight: number; clientHeight: number }

export const distanceFromBottom = (g: Geometry): number => g.scrollHeight - g.scrollTop - g.clientHeight;

/** The button shows past 96 px and hides under 24 px; in between it keeps what it was doing, so it does not flicker. */
export function showLatestButton(g: Geometry, was: boolean): boolean {
  const d = distanceFromBottom(g);
  if (d > SHOW_ABOVE) return true;
  if (d < HIDE_BELOW) return false;
  return was;
}

/** Following stops when the person scrolls up themselves and starts again at the bottom. */
export function followAfterScroll(g: Geometry, following: boolean, byPerson: boolean): boolean {
  if (distanceFromBottom(g) < HIDE_BELOW) return true;
  return byPerson ? false : following;
}
