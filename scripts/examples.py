"""Write the example documents in docs/examples from a fake-model chat: `make examples`.

Runs the chat app in memory (no database, no key): a Research request, then a Patent request
with INV-1 and INV-4 selected and INV-4's missing details answered "Unknown". The documents the
app saves (competitor landscape, invention review memo, counsel packets) are written as Markdown.
Run from `backend/` with PYTHONPATH=src:. (the Makefile does that).
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from harness.api.documents.models import KIND
from tests.support import ALICE
from tests.unit.test_chat_endpoint import Chat, interrupt_of

OUT = Path(__file__).resolve().parents[1] / "docs" / "examples"
NAMES = {
    "Competitor landscape": "competitor-landscape.md",
    "Invention review memo": "invention-review-memo.md",
    "Counsel packet INV-1": "counsel-packet-INV-1.md",
}


async def main() -> None:
    chat = Chat()
    await chat.say(
        "t-r",
        "Research who already solves room occupancy sensing and what customers say is missing.",
    )
    card = interrupt_of(
        await chat.say(
            "t-p", "Review our patent disclosures: which deserve counsel review?"
        )
    )
    pick = {
        "kind": "answer",
        "interruptId": card["id"],
        "answer": {"first": "INV-1", "second": "INV-4"},
    }
    card = interrupt_of(await chat.resume("t-p", card, pick))
    while card["id"].startswith("ask-") and "-gap-" in card["id"]:
        reply = {
            "kind": "answer",
            "interruptId": card["id"],
            "answer": {"answer": "Unknown"},
        }
        card = interrupt_of(await chat.resume("t-p", card, reply))
    latest: dict[str, tuple[int, str]] = {}
    for row in await chat.stack.artifacts.list_for_user(ALICE):
        if row.kind != KIND:
            continue
        body = (
            json.loads(row.content)
            if row.content.startswith("{")
            else {"markdown": row.content}
        )
        title = str(
            body.get("title") or body.get("markdown", "").splitlines()[0].lstrip("# ")
        )
        if title in NAMES and row.version >= latest.get(title, (0, ""))[0]:
            latest[title] = (row.version, str(body.get("markdown", row.content)))
    OUT.mkdir(parents=True, exist_ok=True)
    for title, (_, text) in sorted(latest.items()):
        (OUT / NAMES[title]).write_text(text.rstrip() + "\n")
        print(f"wrote docs/examples/{NAMES[title]}")


if __name__ == "__main__":
    asyncio.run(main())
