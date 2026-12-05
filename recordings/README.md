# Recordings

* `claude_run.json`: the final live Claude run, written by `make record` (see docs/recording.md). It holds model answers only, never keys. A test replays it offline.
* `walkthrough/`: the offline walkthrough (fake model, final code), two parts with an API restart between them. `make walkthrough`.
* `walkthrough-live/`: the same walkthrough on live Claude, recorded on 4 Dec before the model wrote each step's code. `make walkthrough-live`.
