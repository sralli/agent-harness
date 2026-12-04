"""R18 and R24: a publication's source URL goes from the fixture through the patent tools to the
families the Patent run saves. A publication with no URL says Unknown."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from tests.support import ALICE
from tests.unit.test_chat_endpoint import Chat, interrupt_of

from harness.api.wiring import BACKEND

PATENT = "Review our patent disclosures: which deserve counsel review?"


async def families(chat: Chat) -> list[dict[str, object]]:
    rows = [
        a for a in await chat.stack.artifacts.list_for_user(ALICE) if a.kind == "prior-art-families"
    ]
    found: list[dict[str, object]] = json.loads(max(rows, key=lambda r: r.version).content)[
        "families"
    ]
    return [m for f in found for m in f["members"]]  # type: ignore[union-attr]


async def test_every_member_keeps_the_url_the_fixture_gave() -> None:
    chat = Chat()
    interrupt_of(await chat.say("t-url", PATENT))
    members = await families(chat)
    assert members
    for m in members:
        assert m["source_url"] == f"https://patents.example/{m['publication_id']}"


async def test_a_publication_with_no_url_is_unknown_not_empty(tmp_path: Path) -> None:
    world = tmp_path / "fixtures"
    shutil.copytree(BACKEND / "fixtures", world, ignore=shutil.ignore_patterns("__pycache__"))
    path = world / "patents" / "publications.json"
    data = json.loads(path.read_text())
    del data["publications"][0]["source_url"]
    path.write_text(json.dumps(data))
    chat = Chat(fixtures=world)
    interrupt_of(await chat.say("t-url2", PATENT))
    by_id = {str(m["publication_id"]): m for m in await families(chat)}
    first = data["publications"][0]["publication_id"]
    assert by_id[first]["source_url"]["kind"] == "unknown"  # type: ignore[index]
    assert all(m["source_url"] != "" for m in by_id.values())
