import { btnPrimary } from "../ui";

/** Starts a recheck through the chat's normal send path; off while a run streams or a question or approval is open. */
export function RecheckButton({ running, onRecheck }: { running: boolean; onRecheck: () => void }) {
  return <button type="button" className={`${btnPrimary} w-full`} disabled={running} onClick={onRecheck}>Recheck affected work</button>;
}
