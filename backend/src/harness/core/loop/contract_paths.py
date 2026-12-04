"""Paths into saved JSON content, so a contract can say where to look and a failure can say where.

A path is dot-separated. A segment is a key, `a|b` for either key, or `*` for every key. A suffix
`[]` walks a list and `{}` walks the values of an object. `$` is the content itself. A segment of
only `[]` or `{}` is the current node itself, so `[].status` is every item of a top-level list.
A key that is not there gives no hit (the contract's `fields` and `require` say what must be
there); a key that holds the wrong kind of value is reported.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import cast

LABEL_KEYS = (
    "company",
    "name",
    "candidate",
    "invention_id",
    "publication_id",
    "family_id",
    "feature",
    "theme",
    "keyword",
    "item",
    "field",
    "form",
    "packet",
)
_SEGMENT = re.compile(r"^([\w*|]*)(\[\]|\{\})?$")


@dataclass(frozen=True)
class Hit:
    loc: str  # where it is, naming list items by their company, candidate or feature
    value: object


def as_obj(value: object) -> dict[str, object] | None:
    return cast("dict[str, object]", value) if isinstance(value, dict) else None


def as_list(value: object) -> list[object] | None:
    return cast("list[object]", value) if isinstance(value, list) else None


def present(value: object) -> bool:
    """A value that says something: not missing, blank, or an empty list or object."""
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, dict)):
        return bool(cast("list[object]", value))
    return True


def dotted(node: object, key: str) -> object:
    """`node["a"]["b"]` for the key `a.b`; None when any step is not there."""
    current: object = node
    for part in key.split("."):
        obj = as_obj(current)
        if obj is None:
            return None
        current = obj.get(part)
    return current


def label_of(item: object, index: int) -> str:
    """Up to two of the item's own names (company and field, say), else its index."""
    names: list[str] = []
    obj = as_obj(item)
    if obj is not None:
        for key in LABEL_KEYS:
            value = obj.get(key)
            if isinstance(value, str) and value.strip() and value not in names:
                names.append(value[:40])
    return "/".join(names[:2]) or str(index)


def _join(loc: str, name: str) -> str:
    return f"{loc}.{name}" if loc else name


def walk(content: object, path: str) -> tuple[list[Hit], list[str]]:
    """Every node at `path`, and the places where the content has the wrong shape for it."""
    hits = [Hit("", content)]
    problems: list[str] = []
    for segment in path.split("."):
        segment = "" if segment == "$" else segment  # noqa: PLW2901  # `$` is the content itself
        parsed = _SEGMENT.match(segment)
        if parsed is None:
            return [], [f"the path '{path}' is not valid"]
        names, container = parsed.group(1), parsed.group(2)
        named: list[Hit] = []
        for hit in hits:
            obj = as_obj(hit.value)
            if not names:
                named.append(hit)
            elif obj is not None:
                keys = list(obj) if names == "*" else [n for n in names.split("|") if n in obj]
                named.extend(Hit(_join(hit.loc, k), obj[k]) for k in keys)
            else:
                problems.append(f"{hit.loc or 'the content'} should be an object")
        hits = _into(named, container, problems)
    return hits, problems


def _into(hits: list[Hit], container: str | None, problems: list[str]) -> list[Hit]:
    if container is None:
        return hits
    out: list[Hit] = []
    for hit in hits:
        items, obj = as_list(hit.value), as_obj(hit.value)
        if container == "[]" and items is not None:
            out.extend(Hit(f"{hit.loc}[{label_of(v, i)}]", v) for i, v in enumerate(items))
        elif container == "{}" and obj is not None:
            out.extend(Hit(_join(hit.loc, k), v) for k, v in obj.items())
        else:
            what = "a list" if container == "[]" else "an object"
            problems.append(f"{hit.loc or 'the content'} should be {what}")
    return out
