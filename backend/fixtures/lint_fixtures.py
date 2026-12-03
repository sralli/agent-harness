"""Fixture lint: real SYNTHETIC labels, unique SYN- ids, every trap names a test."""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).parent
SKIP = {"lint_fixtures.py"}
SYN_ID = re.compile(r"SYN-(?:[A-Z]{2,3}-\d{7}|FAM-[A-Z])")
SYN_TOKEN = re.compile(r"SYN-[A-Za-z0-9-]+")
NUMBER_ID = re.compile(r"\b(?:US|EP|WO)\s?\d{6,}[A-Z]?\d?\b")
PUBLICATION_FILES = ("patents/publications.json", "changes/new_family_E.json")


def _files(root: Path) -> list[Path]:
    return [
        p
        for p in sorted(root.rglob("*"))
        if p.is_file() and p.name not in SKIP and "__pycache__" not in p.parts
    ]


def _has_label(path: Path, text: str) -> bool:
    if path.suffix == ".json":
        try:
            label = json.loads(text).get("label", "")
        except (json.JSONDecodeError, AttributeError):
            return False
        return isinstance(label, str) and label.startswith("SYNTHETIC")
    first = text.splitlines()[0] if text else ""
    if path.suffix == ".html":
        return first.startswith("<!-- SYNTHETIC")
    return first.startswith("> SYNTHETIC")


def lint(root: Path = ROOT) -> list[str]:
    errors: list[str] = []
    files = _files(root)
    for path in files:
        text = path.read_text(encoding="utf-8")
        rel = path.relative_to(root)
        if not _has_label(path, text):
            errors.append(f"{rel}: missing SYNTHETIC label on its first line or label field")
        if NUMBER_ID.search(text):
            errors.append(f"{rel}: contains a real-looking patent number")
    defined: dict[str, str] = {}
    for rel in PUBLICATION_FILES:
        path = root / rel
        if not path.exists():
            errors.append(f"{rel}: missing")
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        fams = data["families"] if "families" in data else [data["family"]]
        ids = [("family", f["family_id"]) for f in fams]
        ids += [("publication", p["publication_id"]) for p in data["publications"]]
        for kind, ident in ids:
            if not SYN_ID.fullmatch(ident):
                errors.append(f"{rel}: {kind} id {ident} is not a SYN- id")
            if ident in defined:
                errors.append(f"duplicate id {ident} in {rel} and {defined[ident]}")
            defined[ident] = rel
    for path in files:
        for token in SYN_TOKEN.findall(path.read_text(encoding="utf-8")):
            if token not in defined and path.name not in ("README.md", "TRAPS.md"):
                errors.append(f"{path.relative_to(root)}: {token} is not defined")
    traps_path = root / "TRAPS.md"
    rows = [
        r for r in traps_path.read_text(encoding="utf-8").splitlines() if re.match(r"\| T\d\d ", r)
    ]
    if not rows:
        errors.append("TRAPS.md lists no traps")
    for row in rows:
        cols = [c.strip() for c in row.strip("|").split("|")]
        if len(cols) != 3 or not cols[2]:
            errors.append(f"trap without a test: {row}")
            continue
        for ref in re.findall(r"`([^`]+\.(?:json|html|md))`", cols[1]):
            if not (root / ref).exists():
                errors.append(f"trap points at missing file {ref}")
    return errors


def main() -> int:
    errors = lint()
    for e in errors:
        print(e)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
