"""Named content rules a contract can ask for. Each is a pure function over the saved content.

A rule gets the parsed content and its spec and returns one line per problem, each naming the
item and saying what to do. `RULES` pairs each rule with a short text for the model's brief.
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Protocol

from harness.core.loop.contract_paths import Hit, as_list, as_obj, dotted, present, walk
from harness.domain.results import RuleSpec, SdkCall
from harness.domain.types import ToolOutcome

READY_STATUSES = ("complete", "missing", "needs_counsel")


class LegalWords(Protocol):
    """The legal-boundary check: the phrases in a text that give a legal view."""

    def phrases(self, text: str) -> list[str]: ...


@dataclass(frozen=True)
class RuleEnv:
    legal: LegalWords
    intake_ids: Callable[[], Awaitable[list[str]]]  # the inventions in this thread's intake records
    cite_problem: Callable[[object], Awaitable[str | None]]  # why an id@version resolves to nothing
    calls: list[SdkCall]  # what the run did, for rules that read what a tool answered


type RuleFn = Callable[[RuleEnv, object, RuleSpec], Awaitable[list[str]]]


def _hits(content: object, spec: RuleSpec) -> tuple[list[Hit], list[str]]:
    hits: list[Hit] = []
    problems: list[str] = []
    for path in spec.at:
        found, bad = walk(content, path)
        hits += found
        problems += [f"{p}; save it that way" for p in bad]
    return hits, problems


async def enum(_: RuleEnv, content: object, spec: RuleSpec) -> list[str]:
    hits, out = _hits(content, spec)
    for h in hits:
        if str(h.value) not in spec.values:
            out.append(f"{h.loc} is '{h.value}'; use one of {', '.join(spec.values)}")
    return out


async def min_items(_: RuleEnv, content: object, spec: RuleSpec) -> list[str]:
    hits, out = _hits(content, spec)
    for h in hits:
        if not as_list(h.value):
            out.append(
                f"{h.loc} must list at least one item; an empty result is a failed step, so "
                "search again with fewer, more general words, or say why none applies"
            )
    return out


async def min_items_if_read(_: RuleEnv, content: object, spec: RuleSpec) -> list[str]:
    """The list at `at` has an item when the count at `values[0]` says the step read something."""
    hits, out = _hits(content, spec)
    read = dotted(content, spec.values[0])
    if isinstance(read, bool) or not isinstance(read, int | float) or read <= 0:
        return out
    for h in hits:
        if not as_list(h.value):
            out.append(
                f"{h.loc} is empty although {spec.values[0]} is {read:g}; "
                "the step read its inputs, so list what they say or mark each item unverified"
            )
    return out


async def no_empty_strings(_: RuleEnv, content: object, spec: RuleSpec) -> list[str]:
    hits, out = _hits(content, spec)
    for h in hits:
        if isinstance(h.value, str) and not h.value.strip():
            out.append(f"{h.loc} is an empty string; fill it or leave the field out")
    return out


async def contains(_: RuleEnv, content: object, spec: RuleSpec) -> list[str]:
    hits, out = _hits(content, spec)
    for h in hits:
        text = str(h.value).lower()
        for needed in spec.values:
            if needed.lower() not in text:
                out.append(f"{h.loc} must say '{needed}'")
    return out


async def pattern(_: RuleEnv, content: object, spec: RuleSpec) -> list[str]:
    hits, out = _hits(content, spec)
    for h in hits:
        if not isinstance(h.value, str) or re.fullmatch(spec.values[0], h.value) is None:
            out.append(f"{h.loc} is '{h.value}'; write it as {spec.values[1]}")
    return out


def _texts(value: object) -> list[str]:
    if isinstance(value, str):
        return [value]
    items, obj = as_list(value), as_obj(value)
    if items is not None:
        return [t for v in items for t in _texts(v)]
    if obj is not None:
        return [t for v in obj.values() for t in _texts(v)]
    return []


async def no_legal_words(env: RuleEnv, content: object, spec: RuleSpec) -> list[str]:
    hits, out = _hits(content, spec)
    for h in hits:
        for text in _texts(h.value):
            for phrase in env.legal.phrases(text):
                out.append(
                    f"{h.loc} says '{phrase}', which is a legal view; state what the records "
                    "show and leave the view to counsel"
                )
    return out


async def unique(_: RuleEnv, content: object, spec: RuleSpec) -> list[str]:
    hits, out = _hits(content, spec)
    seen: set[str] = set()
    for h in hits:
        key = str(h.value).casefold()
        if key in seen:
            out.append(f"{h.loc} repeats '{h.value}'; keep one row for each")
        seen.add(key)
    return out


async def covers_intake(env: RuleEnv, content: object, spec: RuleSpec) -> list[str]:
    hits, out = _hits(content, spec)
    wanted = await env.intake_ids()
    have = {str(h.value) for h in hits}
    out += [f"no recommendation for {inv}; add one row for it" for inv in wanted if inv not in have]
    out += [f"{h.loc} is not an invention in the intake records" for h in hits
            if wanted and str(h.value) not in wanted]  # fmt: skip
    return out


def _dot(hit: Hit) -> str:
    return f"{hit.loc}." if hit.loc else ""


def _statuses(node: dict[str, object]) -> list[str]:
    fields = as_obj(node.get("fields"))
    out = [str(v) for v in fields.values()] if fields is not None else []
    for form in as_list(node.get("forms")) or []:
        inner = as_obj(form)
        out += _statuses(inner) if inner is not None else []
    return out


async def readiness_from_fields(_: RuleEnv, content: object, spec: RuleSpec) -> list[str]:
    """Readiness is computed from the field statuses: draft, then needs_counsel, then ready."""
    hits, out = _hits(content, spec)
    for h in hits:
        node = as_obj(h.value)
        if node is None:
            continue
        statuses = _statuses(node)
        want = (
            "draft"
            if "missing" in statuses
            else "needs_counsel"
            if "needs_counsel" in statuses
            else "ready"
        )
        if node.get("readiness") != want:
            out.append(
                f"{_dot(h)}readiness is '{node.get('readiness')}' but its field statuses give "
                f"'{want}'; readiness comes from the statuses, never from a request"
            )
        blockers, fields = as_list(node.get("blockers")), as_obj(node.get("fields"))
        if blockers is not None and fields is not None:
            missing = sorted(k for k, v in fields.items() if v == "missing")
            if sorted(str(b) for b in blockers) != missing:
                out.append(f"{_dot(h)}blockers must list exactly the missing fields: {missing}")
    return out


async def cites_resolve(env: RuleEnv, content: object, spec: RuleSpec) -> list[str]:
    """Every citation names an artifact version or a document that exists."""
    hits, out = _hits(content, spec)
    for h in hits:
        problem = await env.cite_problem(h.value)
        if problem:
            out.append(f"{h.loc} cites {problem}")
    return out


async def unverified_means_more_evidence(
    env: RuleEnv, content: object, spec: RuleSpec
) -> list[str]:
    """When a publication could not be read, no candidate may be sent on to counsel review.

    The failed fetches come from what `patents.fetch` answered in the run, not from the content.
    """
    hits, out = _hits(content, spec)
    failed = sorted(
        {
            str(c.args.get("id"))
            for c in env.calls
            if c.tool == "patents.fetch" and c.result.outcome is not ToolOutcome.OK
        }
    )
    if not failed:
        return out
    for h in hits:
        node = as_obj(h.value)
        if node is not None and node.get("action") != "more_evidence":
            out.append(
                f"{h.loc} action is '{node.get('action')}' but publications failed to fetch "
                f"({failed}); a failed fetch is never read as no overlap, so use more_evidence"
            )
    return out


async def company_status_from_pages(_: RuleEnv, content: object, spec: RuleSpec) -> list[str]:
    """One failed page makes the whole company unverified, and a company with none is verified."""
    hits, out = _hits(content, spec)
    for h in hits:
        node = as_obj(h.value)
        if node is None:
            continue
        pages = [as_obj(p) or {} for p in as_list(node.get("pages")) or []]
        want = "unverified" if any(p.get("status") == "unverified" for p in pages) else "verified"
        if node.get("status") != want:
            out.append(f"{h.loc} status is '{node.get('status')}' but its pages make it '{want}'")
    return out


async def unverified_cells_have_source(_: RuleEnv, content: object, spec: RuleSpec) -> list[str]:
    """A cell marked unverified must trace to a source in `sources` that failed to fetch."""
    hits, out = _hits(content, spec)
    sources = [as_obj(s) or {} for s in as_list(dotted(content, "sources")) or []]
    failed = any(s.get("status") == "unverified" for s in sources)
    for h in hits:
        node = as_obj(h.value)
        if node is not None and node.get("state") == "unverified" and not failed:
            out.append(
                f"{h.loc} is unverified but no source in 'sources' failed to fetch; "
                "list the failed page with its reason"
            )
    return out


MARKUP = re.compile(r"<[a-zA-Z/][^>]*>")
VALUE_MAX = 200  # a value is the stated item, never a page


async def value_in_excerpt(_: RuleEnv, content: object, spec: RuleSpec) -> list[str]:
    """A quoted value is plain text the excerpt contains: the price, not the page that holds it."""
    hits, out = _hits(content, spec)
    for h in hits:
        node = as_obj(h.value)
        if node is None or not isinstance(node.get("value"), str):
            continue
        value, excerpt = str(node["value"]), str(node.get("excerpt") or "")
        if MARKUP.search(value) or len(value) > VALUE_MAX:
            out.append(
                f"{h.loc}.value is page text ({len(value)} characters); save only the stated "
                "item, e.g. the price itself"
            )
        elif " ".join(value.lower().split()) not in " ".join(excerpt.lower().split()):
            out.append(
                f"{h.loc}.value '{value}' is not in its excerpt; quote the excerpt that says it"
            )
    return out


EXPERIMENT_TEXTS = ("hypothesis", "measure", "support_if", "against_if", "otherwise")


async def experiment_reading_rules(_: RuleEnv, content: object, spec: RuleSpec) -> list[str]:
    """A designed experiment states its hypothesis, measure and how to read each result."""
    if not isinstance(dotted(content, "design"), str):
        return []  # the design is an explicit Unknown: there is nothing to read yet
    return [
        f"the experiment has a design but no '{key}'; say how the result will be read"
        for key in EXPERIMENT_TEXTS
        if not present(dotted(content, key))
    ]


RULES: dict[str, tuple[RuleFn, str]] = {
    "enum": (enum, "{at} is one of {values}"),
    "min_items": (min_items, "{at} lists at least one item"),
    "min_items_if_read": (
        min_items_if_read,
        "{at} lists an item when {values} says something was read",
    ),
    "no_empty_strings": (no_empty_strings, "{at} is never an empty string"),
    "contains": (contains, "{at} says {values}"),
    "pattern": (pattern, "{at} is written as {format}"),
    "no_legal_words": (no_legal_words, "no legal opinion words in {at}"),
    "unique": (unique, "{at} has no repeats"),
    "covers_intake": (covers_intake, "one row for each invention in the intake records"),
    "readiness_from_fields": (
        readiness_from_fields,
        "readiness follows the field statuses (any missing: draft; any needs_counsel: "
        "needs_counsel; else ready)",
    ),
    "cites_resolve": (cites_resolve, "each citation in {at} names a saved artifact or a document"),
    "unverified_means_more_evidence": (
        unverified_means_more_evidence,
        "when a publication failed to fetch every action is more_evidence",
    ),
    "company_status_from_pages": (
        company_status_from_pages,
        "a company with one failed page is unverified",
    ),
    "unverified_cells_have_source": (
        unverified_cells_have_source,
        "an unverified cell needs a failed page in sources",
    ),
    "value_in_excerpt": (
        value_in_excerpt,
        "each quoted value in {at} is the stated item, plain text found in its excerpt",
    ),
    "experiment_reading_rules": (
        experiment_reading_rules,
        "a designed experiment has hypothesis, measure, support_if, against_if and otherwise",
    ),
}


def describe(spec: RuleSpec) -> str:
    template = RULES[spec.name][1] if spec.name in RULES else spec.name
    fmt = spec.values[1] if len(spec.values) > 1 else ""
    values = ", ".join(spec.values)
    return template.format(at=", ".join(spec.at), values=values, format=fmt)
