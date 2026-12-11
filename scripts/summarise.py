"""Summarise a simulator CSV (from `python -m raceproof.sim --seeds N --out`).

Every number in the output is computed here from the CSV. Nothing is typed
by hand.

  python scripts/summarise.py experiments/e1_buggy.csv [--out summary.md]

Definitions:
  broke  run where some endpoint resolved to no IPs at some step (I1 or I3)
  stuck  run where one endpoint stayed broken for k recovery passes (I4,
         counted per endpoint, DECISIONS.md D10)
  broken at end  run with some endpoint broken (I1/I3) after the last step
  I2     run where an endpoint's generation went backwards at some step
  median statistics.median (mean of the two middle values for even n)
  p90    nearest-rank: sorted(values)[ceil(0.9 * n) - 1]
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import math
import statistics
import sys
from pathlib import Path


def p90(values: list[int]) -> int:
    s = sorted(values)
    return s[math.ceil(0.9 * len(s)) - 1]


def _fmt(x: float) -> str:
    return f"{x:g}"


def _rate(n: int, total: int) -> tuple[str, str]:
    return f"{n}/{total}", f"{100 * n / total:.1f}%"


def _distribution(label: str, values: list[int]) -> str:
    if not values:
        return f"| {label} | 0 | n/a | n/a |"
    return f"| {label} | {len(values)} | {_fmt(statistics.median(values))} | {p90(values)} |"


def _unique(rows: list[dict[str, str]], col: str, empty: str) -> str:
    vals = sorted({r.get(col, "") for r in rows}, key=lambda v: (v == "", v))
    return ", ".join(v if v != "" else empty for v in vals)


def summarise(path: str | Path) -> str:
    raw = Path(path).read_bytes()
    rows = list(csv.DictReader(io.StringIO(raw.decode())))
    if not rows:
        raise ValueError(f"{path}: no rows")
    n = len(rows)
    seeds = [int(r["seed"]) for r in rows]

    broke = [r for r in rows if r["broke"] == "1"]
    stuck = [r for r in rows if r["stuck"] == "1"]
    at_end = [r for r in rows if r["broken_at_end"] == "1"]
    i2 = [r for r in rows if r["first_I2"] != ""]
    anyv = [r for r in rows if r["first_violation_step"] != ""]

    first_violation = [int(r["first_violation_step"]) for r in broke]
    first_break = [
        min(int(r[c]) for c in ("first_I1", "first_I3") if r[c] != "") for r in broke
    ]
    first_stuck = [int(r["first_I4"]) for r in stuck]

    out = [
        f"### {Path(path).name}",
        "",
        "| Run | Value |",
        "|---|---|",
        f"| CSV sha256 | `{hashlib.sha256(raw).hexdigest()}` |",
        f"| Seeds | {min(seeds)}-{max(seeds)} ({n} runs) |",
        f"| Steps | {_unique(rows, 'steps', 'n/a')} |",
        f"| Endpoints | {_unique(rows, 'endpoints', 'n/a')} |",
        f"| k | {_unique(rows, 'k', 'n/a')} |",
        f"| cleanup_keep | {_unique(rows, 'cleanup_keep', 'none (cleanup off)')} |",
        f"| Fixes | {_unique(rows, 'fixes', 'none (buggy)')} |",
        f"| keep_newest (Fix B only) | {_unique(rows, 'keep_newest', 'n/a')} |",
        "",
        "| Outcome | Runs | Rate |",
        "|---|---|---|",
        "| broke (any I1 or I3) | {} | {} |".format(*_rate(len(broke), n)),
        "| stuck (I4) | {} | {} |".format(*_rate(len(stuck), n)),
        "| broken at end (I1 or I3 after the last step) | {} | {} |".format(*_rate(len(at_end), n)),
        "| I2 (generation went backwards) | {} | {} |".format(*_rate(len(i2), n)),
        "| any invariant | {} | {} |".format(*_rate(len(anyv), n)),
        "",
        "| Time to failure (step index) | Runs | Median | p90 |",
        "|---|---|---|---|",
        _distribution("first violation of any invariant (broke runs)", first_violation),
        _distribution("first break, min(I1, I3) (broke runs)", first_break),
        _distribution("first stuck, I4 (stuck runs)", first_stuck),
        "",
    ]
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("csv")
    p.add_argument("--out", help="also write the summary to this file")
    args = p.parse_args(argv)
    text = summarise(args.csv)
    print(text, end="")
    if args.out:
        Path(args.out).write_text(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
