"""request-handoff: request a send per packet; never for a draft."""

import json
from typing import Any

from harness_sdk import artifacts, finish, packets

type Rec = dict[str, Any]  # Any: JSON records from tools and artifacts

params: Rec = globals().get("PARAMS") or {}
if "packets" not in params:
    finish(json.dumps({"status": "blocked", "reason": "missing input: PARAMS['packets']"}))
else:
    results: list[Rec] = []
    to_request: list[Rec] = []
    for item in params["packets"]:
        body = json.loads(
            artifacts.get(artifact_id=item["packet_id"], version=int(item["version"]))["content"]
        )
        row: Rec = {
            "candidate": item["candidate"],
            "packet": f"{item['packet_id']}@{item['version']}",
        }
        if body["readiness"] == "draft":
            row |= {"status": "blocked", "reason": "packet is a draft: fields are missing"}
        else:
            row["status"] = "approval_requested"
            to_request.append(item)
        results.append(row)
    if to_request:  # evidence for the gate: saved before the first request pauses the run
        artifacts.save(kind="handoff-request", content=json.dumps(results, sort_keys=True))
    for item in to_request:  # last: the first request pauses the run until a person decides
        packets.request_send(
            packet_id=item["packet_id"],
            version=int(item["version"]),
            recipient=str(params.get("recipient", "counsel")),
        )
    finish(json.dumps({"handoff": results}, sort_keys=True))
