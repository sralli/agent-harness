# Demo walkthrough

`make demo` runs `scripts/demo.py` on the fake model: offline, no database, no key. It uses in-memory stores that live for the whole run, so "restart" means a new set of services (door, sandbox, loop, tracker) built over the same stores, then boot recovery. The older Postgres crash demo is `make demo-crash`.

What each part proves:

| Part | What you see | Where it comes from |
|---|---|---|
| 1. Two agents | both messages are routed and run by the same parent loop; Research runs every phase, Patent stops at `select` | `core/loop`, `core/router`, gates in `agents/*/phases.py` |
| 2. Approval | the tool door raises each approval (via request-handoff): reject (nothing sent), request again, approve v1; INV-1 v1 sent twice gives one delivery; INV-4 (a draft) gets no request | `core/gateway` + `core/approvals` (fingerprint, `SendApprovalRaiser`, `SendOnce`) |
| 3. Change files | `fixtures/changes/new_family_E.json` (closer prior art) and `new_contributor.json` (outside contributor P-5) are merged into the fixtures | `scripts/demo.py` |
| 4. Restart | new process, boot recovery hashes the collections and finds the change | `core/recovery`, `core/changes` |
| 5. Consequences | stale, cancelled, blocked, untouched, v2, and a late request to send v1 again being blocked | stored records, not model prose |

The demo prints stored records only. The test `test_the_story_runs_offline_on_the_fake_model` asserts the same facts on records.

## Output (captured from `make demo`)

On the fake model, the code "written" for each step is the skill's tested script, so every step passes on the first attempt. The live run's numbers are in [quality.md](quality.md).

```text
first boot: fixture collections recorded as version 1
== 1. Two agents, one runtime
[research] routed to 'research': done; 8 saved artifacts
    phases: scope=done, discover=done, check=done, voice=done, synthesize=done, publish=done
[patent] routed to 'patent': blocked (missing: selection); 8 saved artifacts
    phases: intake=done, prior_art=done, compare=done, recommend=done, select=blocked
Research runs every phase, voice of customer included, and saves its outputs.
The Patent agent stopped at 'select': only a person may choose the candidates.

== 2. Selection, packets, approval (reject once, approve v1, send once)
selected INV-1: packet art_bc837c4ca87cb21e v1 (needs_counsel)
selected INV-4: packet art_8402321180cce262 v1 (draft)
the tool door raised approval apr_1 for art_bc837c4ca87cb21e@1: {'tool': 'packets.request_send', 'recipient': 'counsel', 'packet': 'art_bc837c4ca87cb21e@1', 'input_versions': ['art_bb7dcbee1f46e574@1', 'art_8b6ed3b92ca7a4d7@1']}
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
  feature-matrix art_04404f6c866d29bf v1: outside contributor P-5 on INV-1; agreement unknown; SYN-US-5100001 is closer prior art to INV-1
  recommendations art_d7cb819a5fec4a21 v1: outside contributor P-5 on INV-1; agreement unknown; SYN-US-5100001 is closer prior art to INV-1
  form art_bb7dcbee1f46e574 v1: outside contributor P-5 on INV-1; agreement unknown; SYN-US-5100001 is closer prior art to INV-1
  form art_8b6ed3b92ca7a4d7 v1: outside contributor P-5 on INV-1; agreement unknown; SYN-US-5100001 is closer prior art to INV-1
  counsel_packet art_bc837c4ca87cb21e v1: outside contributor P-5 on INV-1; agreement unknown; SYN-US-5100001 is closer prior art to INV-1
CANCELLED approvals:
  apr_3 (packets.request_send -> second-counsel) for art_bc837c4ca87cb21e v1
BLOCKED steps (a person must decide):
  patent-run-s5: outside contributor P-5 on INV-1; agreement unknown; SYN-US-5100001 is closer prior art to INV-1
  patent-run-s6: outside contributor P-5 on INV-1; agreement unknown; SYN-US-5100001 is closer prior art to INV-1
  patent-run-s7: outside contributor P-5 on INV-1; agreement unknown; SYN-US-5100001 is closer prior art to INV-1
  patent-run-s8: outside contributor P-5 on INV-1; agreement unknown; SYN-US-5100001 is closer prior art to INV-1
  patent-run-s9: outside contributor P-5 on INV-1; agreement unknown; SYN-US-5100001 is closer prior art to INV-1
  patent-run-feature-matrix: outside contributor P-5 on INV-1; agreement unknown; SYN-US-5100001 is closer prior art to INV-1
  patent-run-recommend-next-action: outside contributor P-5 on INV-1; agreement unknown; SYN-US-5100001 is closer prior art to INV-1
  patent-run-fill: outside contributor P-5 on INV-1; agreement unknown; SYN-US-5100001 is closer prior art to INV-1
  patent-run-packet: outside contributor P-5 on INV-1; agreement unknown; SYN-US-5100001 is closer prior art to INV-1
  question for counsel: Counsel: confirm P-5's contribution and ownership of INV-1
lineage marked stale: counsel_packet, feature-matrix, form, recommendations
UNTOUCHED: art_8402321180cce262 v1 current
v2 after the recheck:
  recheck-t-patent: rebuilt INV-1; reason: outside contributor P-5 on INV-1; agreement unknown; SYN-US-5100001 is closer prior art to INV-1
  INV-1 packet is now v2 (current); the v1 approval is void and a new send waits until counsel answers the open question (D33a)
a late request to send the superseded v1 again -> blocked: packet art_bc837c4ca87cb21e@1 is stale; request the current version

Done. Every number above comes from stored records, not from model prose.

Who wrote the code
agent / phase / skill | source | attempts | last failed check
research / scope / scope-research@1 | model | 1 | -
research / discover / find-competitors@1 | model | 1 | -
research / discover / resolve-companies@1 | model | 1 | -
research / check / check-pages@1 | model | 1 | -
research / voice / voice-of-customer@1 | model | 1 | -
research / synthesize / type-findings@1 | model | 1 | -
research / synthesize / build-competitor-matrix@1 | model | 1 | -
research / publish / propose-experiment@1 | model | 1 | -
patent / intake / invention-intake@1 | model | 1 | -
patent / intake / gap-questions@1 | model | 1 | -
patent / prior_art / prior-art-search@1 | model | 1 | -
patent / compare / feature-matrix@1 | model | 1 | -
patent / recommend / recommend-next-action@1 | model | 1 | -
patent / compare / feature-matrix@1 | model | 1 | -
patent / recommend / recommend-next-action@1 | model | 1 | -
patent / prepare / fill-disclosure-forms@1 | script | 0 | -
patent / prepare / validate-fields@1 | script | 0 | -
patent / packet / build-counsel-packet@1 | script | 0 | -
patent / handoff / request-handoff@1 | script | 0 | -
patent / handoff / request-handoff@1 | script | 0 | -
patent / handoff / request-handoff@1 | script | 0 | -
patent / compare / feature-matrix@1 | model | 1 | -
patent / recommend / recommend-next-action@1 | model | 1 | -
patent / prepare / fill-disclosure-forms@1 | script | 0 | -
patent / prepare / validate-fields@1 | script | 0 | -
patent / packet / build-counsel-packet@1 | script | 0 | -
17 of 17 skill steps ran model-written code on the first attempt, 0 after feedback, 0 fell back
```

Ids differ per machine only where they are content hashes; they are stable across runs.
