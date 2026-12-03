"""Gitleaks-style secret scan over tracked files. Exit 1 when something looks like a secret."""

import re
import subprocess
import sys
from pathlib import Path

PATTERNS = {
    "private key": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "anthropic key": re.compile(r"sk-ant-[A-Za-z0-9_-]{20,}"),
    "openai-style key": re.compile(r"\bsk-[A-Za-z0-9]{32,}\b"),
    "aws access key": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "github token": re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b"),
    "slack token": re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}\b"),
    "assigned secret": re.compile(
        r"""(?i)\b(api[_-]?key|secret|token|password)\b\s*[:=]\s*["'][A-Za-z0-9/+_-]{16,}["']"""
    ),
}
SKIP_SUFFIXES = (".lock", ".png", ".ico", ".svg")
SKIP_FILES = {"scripts/secret_scan.py", "frontend/package-lock.json"}


def tracked_files() -> list[str]:
    out = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard"],
        check=True,
        capture_output=True,
        text=True,
    )
    return [f for f in out.stdout.splitlines() if f not in SKIP_FILES]


def main() -> int:
    hits: list[str] = []
    for path in tracked_files():
        if path.endswith(SKIP_SUFFIXES):
            continue
        try:
            text = Path(path).read_text(encoding="utf-8")
        except (UnicodeDecodeError, FileNotFoundError, IsADirectoryError):
            continue
        for lineno, line in enumerate(text.splitlines(), 1):
            for name, pat in PATTERNS.items():
                if pat.search(line):
                    hits.append(f"{path}:{lineno}: {name}")
    for h in hits:
        print(h)
    print(f"secret scan: {'FOUND ' + str(len(hits)) if hits else 'clean'}")
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main())
