import { BlockedCallCard, FormStatusCard, PartialCard, ResumedCard } from "./RunCards";
import { ChangeCard, ChangeResultCard } from "./ChangeCards";
import type { TurnCard } from "./scenarios";

/** Draws the cards a run earned. */
export function TurnCards({ cards, running, stale, rechecked, onRecheck }: { cards: TurnCard[]; running: boolean; stale: boolean; rechecked: boolean; onRecheck: () => void }) {
  return (
    <>
      {cards.map((card, i) => {
        switch (card.type) {
          case "change": return <ChangeCard key={`c${i}`} card={card} running={running} stale={stale} rechecked={rechecked} onRecheck={onRecheck} />;
          case "changeResult": return <ChangeResultCard key={`r${i}`} card={card} />;
          case "blocked": return <BlockedCallCard key={card.key} card={card} />;
          case "partial": return <PartialCard key="partial" card={card} />;
          case "resumed": return <ResumedCard key="resumed" card={card} />;
          case "form": return <FormStatusCard key={card.key} card={card} />;
        }
      })}
    </>
  );
}
