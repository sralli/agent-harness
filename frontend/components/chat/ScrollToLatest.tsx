import { ArrowDown } from "../icons";

/** A round button over the thread's bottom edge, shown when the newest text is out of view. */
export function ScrollToLatest({ show, onClick }: { show: boolean; onClick: () => void }) {
  if (!show) return null;
  return (
    <button type="button" aria-label="Scroll to latest" onClick={onClick}
      className="absolute -top-14 left-1/2 flex size-9 -translate-x-1/2 items-center justify-center rounded-full bg-canvas text-ink shadow-float hover:bg-hover focus:outline-none focus-visible:ring-2 focus-visible:ring-accent">
      <ArrowDown />
    </button>
  );
}
