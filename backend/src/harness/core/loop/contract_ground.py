"""Grounding: every item that states something carries a source reference or an explicit marker."""

from __future__ import annotations

from uuid import UUID

from harness.core.loop.contract_paths import Hit, as_obj, dotted, present, walk
from harness.domain.results import GroundSpec, SdkCall
from harness.domain.types import FetchStatus
from harness.ports import EvidenceStore

SOURCE_KEYS = ("source_id",)
EXCERPT_KEYS = ("excerpt_id", "against_excerpt_id")


class EvidenceLookup:
    """What the evidence store holds for one user, plus the excerpts this run just saved.

    The tool door stores a source when a page is fetched but returns an excerpt id without a
    stored row, so an excerpt id also counts when `evidence.excerpt` returned it in this run.
    """

    def __init__(self, store: EvidenceStore, user_id: UUID, calls: list[SdkCall]) -> None:
        self._store = store
        self._user_id = user_id
        self._calls = calls

    async def source_problem(self, source_id: str) -> str | None:
        row = await self._store.get_source(self._user_id, source_id)
        if row is None:
            return f"source_id '{source_id}' is not a source fetched for this user"
        if row.fetch_status is not FetchStatus.OK:
            return f"source_id '{source_id}' is a page that failed to fetch, so nothing can cite it"
        return None

    async def excerpt_problem(
        self, excerpt_id: str, source_id: object, quote: object
    ) -> str | None:
        row = await self._store.get_excerpt(self._user_id, excerpt_id)
        if row is not None:
            found, said = row.source_id, row.quote
        else:
            call = next(
                (
                    c
                    for c in self._calls
                    if c.tool == "evidence.excerpt"
                    and c.result.data.get("excerpt_id") == excerpt_id
                ),
                None,
            )
            if call is None:
                return f"excerpt_id '{excerpt_id}' is not an excerpt saved for this user"
            found, said = str(call.args.get("source_id")), str(call.args.get("quote"))
        if isinstance(source_id, str) and source_id != found:
            return (
                f"excerpt_id '{excerpt_id}' belongs to source '{found}' "
                f"while the item says '{source_id}'"
            )
        if isinstance(quote, str) and quote != said:
            return f"excerpt_id '{excerpt_id}' was saved for a different quote than the one shown"
        return None


def _markers(states: dict[str, list[str]]) -> list[str]:
    return [s for s in states if s in ("unknown", "unverified")]


async def _verify(
    where: str, node: dict[str, object], key: str, evidence: EvidenceLookup
) -> str | None:
    value = node.get(key)
    if not isinstance(value, str):
        return f"{where}: {key} must be a text id, not a {type(value).__name__}"
    if key in SOURCE_KEYS:
        problem = await evidence.source_problem(value)
    elif key in EXCERPT_KEYS:
        quote = node.get("excerpt") if key == "excerpt_id" else None
        problem = await evidence.excerpt_problem(
            value, node.get("source_id") if key == "excerpt_id" else None, quote
        )
    else:
        return None
    return f"{where}: {problem}" if problem else None


async def ground(
    kind: str, content: object, spec: GroundSpec, evidence: EvidenceLookup
) -> list[tuple[str, str]]:
    """(check name, detail) for each item at `spec.at` that is not grounded."""
    hits, problems = walk(content, spec.at)
    out = [("contract.shape", f"{kind} {p}; save it that way") for p in problems]
    for hit in hits:
        out.extend(await _item(kind, hit, spec, evidence))
    return out


async def _item(
    kind: str, hit: Hit, spec: GroundSpec, evidence: EvidenceLookup
) -> list[tuple[str, str]]:
    where = f"{kind} {hit.loc}"
    obj = as_obj(hit.value)
    if obj is None:
        return [("contract.shape", f"{where} should be an object with its own fields")]
    keys = list(spec.require)
    state = dotted(obj, spec.state_key) if spec.state_key else None
    if spec.state_key:
        if state is None:
            keys += spec.states.get("_default", [])
        elif str(state) in spec.states:
            keys += spec.states[str(state)]
        else:
            allowed = ", ".join(s for s in spec.states if s != "_default")
            return [
                (
                    "contract.state",
                    f"{where}: {spec.state_key} '{state}' is not allowed; use one of {allowed}",
                )
            ]
    out: list[tuple[str, str]] = []
    absent = [k for k in dict.fromkeys(keys) if not present(dotted(obj, k))]
    if absent:
        out.append(("contract.missing_key", _missing(where, absent, state, spec)))
    for key in (*SOURCE_KEYS, *EXCERPT_KEYS):
        if _given(obj.get(key)):  # any id the item carries is checked, required or not
            problem = await _verify(where, obj, key, evidence)
            if problem:
                out.append(("contract.unknown_source", problem + _hint(spec)))
    return out


def _given(value: object) -> bool:
    """An id the item states: anything but a missing value or a blank string."""
    return value is not None and not (isinstance(value, str) and not value.strip())


def _hint(spec: GroundSpec) -> str:
    markers = _markers(spec.states)
    return f"; cite a real one or set {spec.state_key} to {' or '.join(markers)}" if markers else ""


def _missing(where: str, keys: list[str], state: object, spec: GroundSpec) -> str:
    markers = _markers(spec.states)
    needs = "state '" + str(state) + "' needs" if state is not None else "needs"
    base = f"{where}: {needs} {', '.join(keys)}"
    add = "add it" if len(keys) == 1 else "add them"
    if markers and state not in markers:
        return f"{base}; {add}, or set {spec.state_key} to {' or '.join(markers)} with a reason"
    return f"{base}; {add}"
