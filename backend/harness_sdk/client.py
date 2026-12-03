"""Bridge to the tool door. Calls are lines on stdin/stdout, prefixed so code output is kept apart.

The server side is `harness.adapters.subprocess_sandbox`. A Docker sandbox would use a socket.
"""

import json
import sys
from typing import Any

_REQ = "\x00SDK "
_DONE = "\x00DONE "


class ToolError(Exception):
    """The tool door did not return outcome "ok"."""


def call(tool: str, args: dict[str, Any]) -> dict[str, Any]:  # Any: JSON payload
    """Send one tool call to the door and return its data."""
    sys.stdout.write(_REQ + json.dumps({"tool": tool, "args": args}) + "\n")
    sys.stdout.flush()
    reply = json.loads(sys.stdin.readline())
    if reply["outcome"] != "ok":
        raise ToolError(f"{reply['outcome']}: {reply['error']}")
    data: dict[str, Any] = reply["data"]  # Any: JSON payload
    return data


def finish(result: str) -> None:
    """Report the code run's result string."""
    sys.stdout.write(_DONE + json.dumps(result) + "\n")
    sys.stdout.flush()
