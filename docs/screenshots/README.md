# Screenshots

Made by `make screenshots` (fake model, real API and Next.js app).

* `06-stale-and-blocked-after-change.png`: the page after the two change files went through the change tracker. The tracker can only list outputs that a step records as its outputs, so it shows the counsel packet as `blocked` but cannot yet show the forms, claim chart and recommendation the tracker marked stale (the app does not wire the change tracker into the live run; see README, Limitations). Read this shot as "the blocked packet is visible", not "only the packet is affected".
* Model mode shows `Unknown` because the run history API does not report it yet.
