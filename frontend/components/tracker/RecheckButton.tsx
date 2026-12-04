import { btnPrimary } from "../ui";

/** Starts a recheck through the chat's normal send path; off while a run streams. */
export function RecheckButton({ running, onRecheck }: { running: boolean; onRecheck: () => void }) {
  return <button type="button" className={`${btnPrimary} w-full`} disabled={running} onClick={onRecheck}>Recheck affected work</button>;
}
