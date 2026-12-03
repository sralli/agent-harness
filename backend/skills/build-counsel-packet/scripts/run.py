"""build-counsel-packet: one packet per selected candidate; readiness comes from the tool."""

import json
from typing import Any

from harness_sdk import artifacts, finish, packets
from harness_sdk.client import ToolError

type Rec = dict[str, Any]  # Any: JSON records from tools and artifacts

params: Rec = globals().get("PARAMS", {})
built: list[Rec] = []
for inv in sorted({str(s) for s in params.get("selected", [])}):
    try:
        ref = packets.build(candidate=inv)
    except ToolError as exc:
        built.append({"candidate": inv, "status": "blocked", "reason": str(exc)})
        continue
    body = json.loads(
        artifacts.get(artifact_id=ref["artifact_id"], version=ref["version"])["content"]
    )
    built.append(
        {
            "candidate": inv,
            "status": "built",
            "packet_id": ref["artifact_id"],
            "version": ref["version"],
            "readiness": body["readiness"],
        }
    )
finish(json.dumps({"packets": built}, sort_keys=True))
