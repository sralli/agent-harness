# Screenshots

Made by `make screenshots` (fake model, real API and Next.js app).

* `06-stale-and-blocked-after-change.png`: the chat after the person typed `apply the change files`. The app's reply is visible: what is stale, which approvals were cancelled (none) and what is blocked until a person decides. The tracker shows the blocked steps with the CH-1 reason. The shot is taken without a reload, because a reload does not restore chat messages.
* The tracker's Activity panel reports the model mode (`fake` here) from the run history and from every tracker event.
* The app marks and blocks; it does not recheck yet (see README, Limitations).
