"""Ask coverage table: docs/asks.yaml joined with pytest results (junit xml of tests/asks).

Usage: coverage_report.py <junit.xml>. Prints every ask with its owning packages and status.
"""

import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def statuses(junit: Path) -> dict[int, str]:
    out: dict[int, str] = {}
    for case in ET.parse(junit).getroot().iter("testcase"):
        m = re.fullmatch(r"test_r(\d+)", case.get("name", ""))
        if not m:
            continue
        if case.find("failure") is not None or case.find("error") is not None:
            status = "FAIL"
        elif (skip := case.find("skipped")) is not None:
            status = "xfail" if skip.get("type") == "pytest.xfail" else "skipped"
        else:
            status = "pass"
        out[int(m.group(1))] = status
    return out


def main(junit: str) -> int:
    asks = yaml.safe_load((ROOT / "docs" / "asks.yaml").read_text())["asks"]
    found = statuses(Path(junit))
    print(f"{'ask':<5} {'status':<8} {'packages':<18} text")
    for a in asks:
        status = found.get(int(a["id"][1:]), "missing")
        print(f"{a['id']:<5} {status:<8} {', '.join(a['packages']):<18} {a['ask']}")
    counts = {s: list(found.values()).count(s) for s in sorted(set(found.values()))}
    print(f"\n{len(asks)} asks: {counts}")
    return 0 if len(found) == len(asks) and "FAIL" not in found.values() else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
