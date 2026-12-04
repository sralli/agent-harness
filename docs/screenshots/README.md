# Screenshots

Made by `make screenshots` (fake model, real API and Next.js app, one browser session). Every shot is the viewport with the subject in the middle, so the composer at the bottom never hides a table row or a card.

* `01-login.png`: the sign-in page.
* `02-research-competitor-table.png`: the Research turn. The routing line says why Research was chosen, the run timeline is closed, the Competitors table sits inside its own turn, and the reply and the output chips follow it.
* `03-run-timeline-and-outputs.png`: the same turn with its run timeline opened (one row per step, tool calls grouped, a failed fetch shown in red) and the inspector's Outputs tab open beside it: named cards with a version, a current pill, what each was made from and an id chip.
* `04-patent-selection-form.png`: the Patent turn up to the selection question. The recommendation table is inside this turn, and the Select phase waits (hollow amber) for a person.
* `05-approval-card.png`: after the selection. Field checks name the inventions they cover, one counsel packet card per invention, and the approval card names the document, the recipient and what it was built from.
* `06-stale-and-blocked-after-change.png`: the card after `apply the change files`: what changed, what is blocked for counsel, what is kept (first six chips, then "+N more"), the counsel question and the "Recheck affected work" button. The Plan tab shows the blocked phases with the CH-1 reason.
* `07-recheck-result.png`: after the person clicked the button. The result card says which recommendation moved and why, that no send was requested for INV-1 (the advice is now "more evidence first" and counsel has an open question), and which packet stays blocked. The rebuilt outputs are v2 and the button is gone.
* The tracker's Activity panel reports the model mode (`fake` here) from the run history and from every tracker event.
