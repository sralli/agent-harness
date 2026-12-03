"""Bridge to the tool door. Calls are lines on stdin/stdout, prefixed so code output is kept apart.

The server side is `harness.adapters.subprocess_sandbox`. A Docker sandbox would use a socket.
"""

import json
import sys
from dataclasses import dataclass
from typing import Any

_REQ = "\x00SDK "
_DONE = "\x00DONE "


class ToolError(Exception):
    """The tool door did not return outcome "ok"."""


@dataclass(frozen=True)
class ApprovalRequired:
    """A send was requested, not made. The run pauses until a person decides."""

    message: str


def _exchange(tool: str, args: dict[str, Any]) -> dict[str, Any]:  # Any: JSON payload
    sys.stdout.write(_REQ + json.dumps({"tool": tool, "args": args}) + "\n")
    sys.stdout.flush()
    reply: dict[str, Any] = json.loads(sys.stdin.readline())  # Any: JSON payload
    return reply


def call(tool: str, args: dict[str, Any]) -> dict[str, Any]:  # Any: JSON payload
    """Send one tool call to the door and return its data."""
    reply = _exchange(tool, args)
    if reply["outcome"] != "ok":
        raise ToolError(f"{reply['outcome']}: {reply['error']}")
    data: dict[str, Any] = reply["data"]  # Any: JSON payload
    return data


def call_request(tool: str, args: dict[str, Any]) -> ApprovalRequired:  # Any: JSON payload
    """Send a request tool. It never delivers: the door answers approval_required."""
    reply = _exchange(tool, args)
    if reply["outcome"] != "approval_required":
        raise ToolError(f"{reply['outcome']}: {reply['error']}")
    return ApprovalRequired(message=str(reply.get("error") or "approval required"))


def finish(result: str) -> None:
    """Report the code run's result string."""
    sys.stdout.write(_DONE + json.dumps(result) + "\n")
    sys.stdout.flush()
