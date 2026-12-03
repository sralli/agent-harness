# Screenshots

Made by `make screenshots` (fake model, real API and Next.js app).

* `06-stale-and-blocked-after-change.png`: the page after the person typed `apply the change files` in the chat. The app merged CH-1 and CH-2, ran the change tracker and replied with what is stale, which approvals were cancelled and what is blocked until a person decides. The shot is taken after a reload, so the tracker shows the thread's steps as the change left them (the INV-1 forms, claim chart, recommendation and packet blocked with the CH-1 reason) while the chat column is empty: the reply itself is not in the picture.
* The tracker's Activity panel reports the model mode (`fake` here) from the run history and from every tracker event.
* The app marks and blocks; it does not recheck yet (see README, Limitations).
