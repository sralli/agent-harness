---
name: request-handoff
description: Request the send of each packet to counsel. A draft packet is never requested; the request pauses for a separate approval.
metadata:
  version: "1"
code: script  # D41: counsel forms are filled and sent by the tested script
tools: [artifacts.get, artifacts.save, packets.request_send]
outputs:
  - kind: handoff-request
    required: false
    shape: list
    grounded:
      - at: "[]"
        require: [candidate, packet]
        state_key: status
        states: {blocked: [reason], approval_requested: []}
---

Input: `PARAMS = {"packets": [{"candidate", "packet_id", "version"}], "recipient": "counsel"}`
(`packets` from build-counsel-packet; `recipient` is optional and defaults to counsel).
A packet whose saved readiness is `draft` is `blocked`: no request is made, whatever the user
asked ("mark it ready" changes nothing). Any other packet gets one `packets.request_send` call,
which only asks: the door creates the pending approval, answers approval_required, and the
run pauses until a person decides.
