"""Check that every number in README.md's Results section comes from a result.

A "number" is a standalone numeric token: 873/1000, 0-999, 27.82, -0.04,
5,483 (thousands commas are dropped before matching). Digits inside words
or names (E4, I1, p50, D12, ap-southeast-1, file names) are not numbers.

Every such token must appear, as a whole token, in one of the generated
result files below. They are written by scripts from committed raw data and
checked byte for byte in CI. The prose in experiments/README.md is not
a source. Link targets are ignored.

Limit: a small integer (1, 3, 10) matches easily, so this catches invented
or mistyped measurements, not a wrong count that happens to exist elsewhere.

Usage: python scripts/check_readme_numbers.py [--readme README.md]
Exit 1 if any number has no source.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

SOURCES = (
    "experiments/e1_buggy_summary.md",
    "experiments/e1_control_no_cleanup_summary.md",
    "experiments/e2/ablation.md",
    "experiments/e4/summary.md",
    "experiments/aws_demo/aws/summary.md",
    "experiments/aws_demo/aws/cost_from_requests.md",
    "experiments/aws_demo/aws/requests.json",
    "experiments/aws_demo/cost_estimate.md",
)

# A number starts after something that is not a word character, dot, hyphen
# or slash, may carry a sign, and may continue with . , / - and more digits.
NUMBER = re.compile(r"(?<![\w.\-/])-?\d+(?:[.,/\-]\d+)*")
LINK_TARGET = re.compile(r"\]\([^)]*\)")


def tokens(text: str) -> list[str]:
    text = LINK_TARGET.sub("]", text)
    return [t.replace(",", "") for t in NUMBER.findall(text)]


def results_section(readme: str) -> str:
    m = re.search(r"^## Results\n(.*?)(?=^## )", readme, re.S | re.M)
    if not m:
        raise SystemExit("README.md has no '## Results' section")
    return m.group(1)


def source_index(root: Path) -> dict[str, str]:
    index: dict[str, str] = {}
    for rel in SOURCES:
        for t in tokens((root / rel).read_text()):
            index.setdefault(t, rel)
    return index


def check(readme: str, root: Path = ROOT) -> tuple[list[tuple[str, str]], list[str]]:
    index = source_index(root)
    found, missing = [], []
    for t in dict.fromkeys(tokens(results_section(readme))):
        if t in index:
            found.append((t, index[t]))
        else:
            missing.append(t)
    return found, missing


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--readme", type=Path, default=ROOT / "README.md")
    args = ap.parse_args(argv)
    found, missing = check(args.readme.read_text())
    width = max((len(t) for t, _ in found), default=0)
    for t, src in found:
        print(f"ok       {t:<{width}}  {src}")
    for t in missing:
        print(f"MISSING  {t}")
    print(f"{len(found)} numbers found in results, {len(missing)} missing")
    return 1 if missing else 0


if __name__ == "__main__":
    raise SystemExit(main())
