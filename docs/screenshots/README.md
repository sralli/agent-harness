# Screenshots

Made by `make screenshots` (fake model, real API and Next.js app, one browser session). Every shot is the viewport with the subject in the middle, so the composer at the bottom never hides a table row or a card.

* `01-login.png`: the sign-in page.
* `02-research-competitor-table.png`: the Research turn. The routing line says why Research was chosen, the run timeline is closed, the Competitors table sits inside its own turn, and the reply and the output chips follow it.
* `03-run-timeline-and-outputs.png`: the same turn with its run timeline opened (one row per step, tool calls grouped, a failed fetch shown in red) and the inspector's Outputs tab open beside it: named cards with a version, a current pill, what each was made from and an id chip.
* `04-patent-selection-form.png`: the Patent turn up to the selection question. The recommendation table is inside this turn, and the Select phase waits (hollow amber) for a person.
* `05-approval-card.png`: after the selection. Field checks name the inventions they cover, one counsel packet card per invention, and the approval card names the document, the recipient and what it was built from.
* `05b-approval-edited.png`: the person pressed Edit, changed the recipient and sent the edit once. The old request is cancelled and the card is back to Approve / Reject / Edit for the fresh request, with the note "Edited. This is a new request; the old one was cancelled." The edit fields carry real labels (Recipient, Packet).
* `06-stale-and-blocked-after-change.png`: the card after `apply the change files`: what changed, what is blocked for counsel, what is kept (first six chips, then "+N more"), the counsel question and the "Recheck affected work" button. The Plan tab shows the blocked phases with the CH-1 reason.
* `07-recheck-result.png`: after the person clicked the button. The result card says which recommendation moved and why, that no send was requested for INV-1 (the advice is now "more evidence first" and counsel has an open question), and which packet stays blocked. The rebuilt outputs are v2 and the button is gone.
* `08-artifact-viewer.png`: the viewer opened from an Outputs card after the recheck. It shows the name, version, status pill and id, a v1 / v2 switcher, the inputs it was made from as clickable chips, and the packet's fields with complete, needs counsel and missing marks. The change card above it now says "Rechecked" instead of offering the button again.
* `09-narrow-recommendations.png`: a 950 px pane. The composer stays pinned to the bottom, the run details are folded away behind "Show run details", and each recommendation has a details row with sources (chips that open the Why? panel), missing information, concerns and what would change it.
* `10-narrow-why-panel.png`: the same pane with the run details open after clicking a source chip. The Why? panel shows the source and its excerpt, or says that none was recorded; with nothing picked it shows the latest claim, or the hint "Click a source chip to see the excerpt it came from".
* The tracker's Activity panel reports the model mode (`fake` here) from the run history and from every tracker event.
