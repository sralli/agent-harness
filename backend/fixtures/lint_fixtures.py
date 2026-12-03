"""Fixture lint: every file says SYNTHETIC, every SYN- id is unique, every trap names a test."""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).parent
SELF = {"lint_fixtures.py"}
SYN_ID = re.compile(r"SYN-[A-Z]{2,3}-\d{7}|SYN-FAM-[A-Z]")


def fixture_files() -> list[Path]:
    return [
        p
        for p in sorted(ROOT.rglob("*"))
        if p.is_file() and p.name not in SELF and "__pycache__" not in p.parts
    ]


def lint() -> list[str]:
    errors: list[str] = []
    for path in fixture_files():
        if "SYNTHETIC" not in path.read_text(encoding="utf-8"):
            errors.append(f"{path.relative_to(ROOT)}: not labelled SYNTHETIC")
        if path.suffix == ".json":
            json.loads(path.read_text(encoding="utf-8"))
    seen: dict[str, str] = {}
    for rel in ("patents/publications.json", "changes/new_family_E.json"):
        data = json.loads((ROOT / rel).read_text(encoding="utf-8"))
        for pub in data["publications"]:
            pid = pub["publication_id"]
            if pid in seen:
                errors.append(f"duplicate id {pid} in {rel} and {seen[pid]}")
            seen[pid] = rel
    fams = json.loads((ROOT / "patents/publications.json").read_text(encoding="utf-8"))["families"]
    fam_ids = [f["family_id"] for f in fams]
    if len(set(fam_ids)) != len(fam_ids):
        errors.append("duplicate family id")
    traps = (ROOT / "TRAPS.md").read_text(encoding="utf-8")
    rows = [r for r in traps.splitlines() if re.match(r"\| T\d\d ", r)]
    if not rows:
        errors.append("TRAPS.md lists no traps")
    for row in rows:
        cols = [c.strip() for c in row.strip("|").split("|")]
        if len(cols) != 3 or not cols[2]:
            errors.append(f"trap without a test: {row}")
        for ref in re.findall(r"`([^`]+\.(?:json|html|md))`", cols[1]):
            if not (ROOT / ref).exists():
                errors.append(f"trap points at missing file {ref}")
    return errors


def main() -> int:
    errors = lint()
    for e in errors:
        print(e)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
