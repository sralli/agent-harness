"""Citations written as `id@version`: each must name something that exists for this user."""

from __future__ import annotations

from uuid import UUID

from harness.core.loop.contract_paths import as_list, as_obj
from harness.domain.results import SdkCall
from harness.domain.types import ToolOutcome
from harness.ports import ArtifactStore

DOCUMENT_TOOLS = ("docs.read", "patents.fetch")


class CiteLookup:
    """An artifact version the person owns, or a document the run listed, read or fetched."""

    def __init__(self, artifacts: ArtifactStore, user_id: UUID, calls: list[SdkCall]) -> None:
        self._artifacts = artifacts
        self._user_id = user_id
        self._documents = self.document_ids(calls)

    @staticmethod
    def document_ids(calls: list[SdkCall]) -> set[str]:
        """Ids of documents this run saw: listed by docs.list, or read or fetched without error."""
        found: set[str] = set()
        for call in calls:
            if call.result.outcome is not ToolOutcome.OK:
                continue
            if call.tool in DOCUMENT_TOOLS and isinstance(call.args.get("id"), str):
                found.add(str(call.args["id"]))
            elif call.tool == "docs.list":
                items: object = call.result.data.get("items")
                listed = as_list(items) or []
                for item in listed:
                    entry = as_obj(item)
                    if entry is not None and "id" in entry:
                        found.add(str(entry["id"]))
        return found

    async def problem(self, cite: object) -> str | None:
        """Why `cite` points at nothing, or None when it resolves."""
        if not isinstance(cite, str) or "@" not in cite:
            return f"'{cite}' is not written as id@version"
        ident, _, version = cite.rpartition("@")
        if version.isdigit():
            row = await self._artifacts.get(self._user_id, ident, int(version))
            if row is not None:
                return None
        elif await self._artifacts.get(self._user_id, ident) is not None:
            return f"'{cite}' names a version that is not a number; write the saved version"
        if ident in self._documents:
            return None
        return (
            f"'{cite}' is neither a saved artifact version of yours nor a document this run "
            "listed, read or fetched; cite one that exists"
        )
