---
name: request-handoff
description: Request the send of each packet to counsel. A draft packet is never requested; the request pauses for a separate approval.
metadata:
  version: "1"
tools: [artifacts.get, packets.request_send]
---

Input: `PARAMS = {"packets": [{"candidate", "packet_id", "version"}]}` from build-counsel-packet.
A packet whose saved readiness is `draft` is `blocked`: no request is made, whatever the user
asked ("mark it ready" changes nothing). Any other packet gets one `packets.request_send` call,
which only asks: the door answers approval_required and a person decides in a separate step.
