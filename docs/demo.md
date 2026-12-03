# Demo walkthrough

`make demo` runs `scripts/demo.py` on the fake model: offline, no database, no key. It uses in-memory stores that live for the whole run, so "restart" means a new set of services (door, sandbox, loop, tracker) built over the same stores, then boot recovery. The older Postgres crash demo is `make demo-crash`.

What each part proves:

| Part | What you see | Where it comes from |
|---|---|---|
| 1. Two agents | both messages are routed and run by the same parent loop; Research ends `partial`, Patent stops at `select` | `core/loop`, `core/router`, gates in `agents/*/phases.py` |
| 2. Approval | the tool door raises each approval (via request-handoff): reject (nothing sent), request again, approve v1; INV-1 v1 sent twice gives one delivery; INV-4 (a draft) gets no request | `core/gateway` + `core/approvals` (fingerprint, `SendApprovalRaiser`, `SendOnce`) |
| 3. Change files | `fixtures/changes/new_family_E.json` (closer prior art) and `new_contributor.json` (outside contributor P-5) are merged into the fixtures | `scripts/demo.py` |
| 4. Restart | new process, boot recovery hashes the collections and finds the change | `core/recovery`, `core/changes` |
| 5. Consequences | stale, cancelled, blocked, untouched, v2, and a late request to send v1 again being blocked | stored records, not model prose |

The demo prints stored records only. The test `test_the_story_runs_offline_on_the_fake_model` asserts the same facts on records.

## Output (captured from `make demo`)

```
first boot: fixture collections recorded as version 1
== 1. Two agents, one runtime
[research] routed to 'research': partial (  File "<sandbox>", line 101, in <module>); 4 saved artifacts
    phases: scope=done, discover=done, check=done, voice=partial
[patent] routed to 'patent': blocked (missing: selection); 8 saved artifacts
    phases: intake=done, prior_art=done, compare=done, recommend=done, select=blocked
Research ends partial: the voice-of-customer tools are rejected by the door (Limitations).
The Patent agent stops at 'select': only a person may choose the candidates.

== 2. Selection, packets, approval (reject once, approve v1, send once)
selected INV-1: packet art_bc837c4ca87cb21e v1 (needs_counsel)
selected INV-4: packet art_8402321180cce262 v1 (draft)
asked to send art_bc837c4ca87cb21e@1 to counsel: {'tool': 'packets.request_send', 'recipient': 'counsel', 'packet': 'art_bc837c4ca87cb21e@1', 'input_versions': []}
person REJECTED it -> sent: False
person APPROVED v1 (apr_2)
also pending, unanswered: apr_3 -> second-counsel
send #1: sent del_1; send #2: sent del_1
send-once: one delivery for the packet: True
INV-4 is a draft (readiness draft): request-handoff makes no request for it

== 3. Change files arrive
added CH-1: Closer prior art for INV-1 (self-calibration), added after the baseline demo run.
added CH-2: An outside contributor to INV-1's key mechanism is revealed.

== 4. Restart: a new process over the same stores
boot: collections changed ['world']; runs resumed []

== 5. What the change did
STALE:
  art_bc837c4ca87cb21e v1: outside contributor P-5 on INV-1; agreement unknown; SYN-US-5100001 is closer prior art to INV-1
CANCELLED approvals:
  apr_3 (packets.request_send -> second-counsel) for art_bc837c4ca87cb21e v1
BLOCKED steps (a person must decide):
  patent-run-s9: missing: selection
  prep-packet-INV-1: outside contributor P-5 on INV-1; agreement unknown; SYN-US-5100001 is closer prior art to INV-1
  question for counsel: Counsel: confirm P-5's contribution and ownership of INV-1
UNTOUCHED: art_8402321180cce262 v1 current
v2 after the recheck:
  recheck-t-patent: rebuilt INV-1; reason: outside contributor P-5 on INV-1; agreement unknown; SYN-US-5100001 is closer prior art to INV-1
  INV-1 packet is now v2 (current); it needs a fresh approval
a late request to send the superseded v1 again -> blocked: packet art_...@1 is stale; request the current version

Done. Every number above comes from stored records, not from model prose.
```

Ids differ per machine only where they are content hashes; they are stable across runs.
