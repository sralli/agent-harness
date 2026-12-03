"""Generate one xfail placeholder test per brief ask from docs/asks.yaml.

Run once; packages then replace their asks' placeholders with real tests.
Never overwrites an existing file.
"""

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "backend" / "tests" / "asks"


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")[:40].strip("_")


def main() -> None:
    asks = yaml.safe_load((ROOT / "docs" / "asks.yaml").read_text())["asks"]
    for a in asks:
        num = int(a["id"][1:])
        path = OUT / f"test_r{num:02d}_{slug(a['ask'])}.py"
        if path.exists():
            continue
        path.write_text(
            f'"""{a["id"]}: {a["ask"]}  (packages: {", ".join(a["packages"])})"""\n\n'
            "import pytest\n\n\n"
            f"@pytest.mark.xfail(reason={a['ask']!r}, strict=True)\n"
            f"def test_r{num:02d}() -> None:\n"
            f'    pytest.fail("not implemented: {a["id"]}")\n'
        )


if __name__ == "__main__":
    main()
