"""Check regenerated simulator CSVs against a committed run, seed by seed.

  python scripts/check_regeneration.py REF experiments/e1_buggy.csv ... [--out FILE]

The originals are read from git (`git show REF:PATH`). After the I4
definition change (DECISIONS.md D10) only the stuck (I4) outcome may differ:

  must match   every column both files share, except `stuck` and
               `first_I4`; `violated` is compared with I4 removed
  may change   `stuck`, `first_I4` (reported as a table, not an error)

Exits 1 if any must-match value differs or the seed sets differ.
"""

from __future__ import annotations

import argparse
import csv
import io
import subprocess
import sys
from pathlib import Path

MAY_CHANGE = ("stuck", "first_I4")


def read_rows(text: str) -> dict[str, dict[str, str]]:
    return {r["seed"]: r for r in csv.DictReader(io.StringIO(text))}


def _without_i4(violated: str) -> str:
    return "|".join(v for v in violated.split("|") if v and v != "I4")


def compare(old: dict[str, dict[str, str]], new: dict[str, dict[str, str]]) -> dict:
    if old.keys() != new.keys():
        return {"seed_sets_differ": True, "mismatches": ["seed sets differ"], "shared": []}
    old_cols = list(next(iter(old.values())))
    new_cols = list(next(iter(new.values())))
    shared = [c for c in old_cols if c in new_cols]
    mismatches: list[str] = []
    down = up = moved = 0
    for seed in sorted(old, key=int):
        a, b = old[seed], new[seed]
        for col in shared:
            if col in MAY_CHANGE:
                continue
            va, vb = a[col], b[col]
            if col == "violated":
                va, vb = _without_i4(va), _without_i4(vb)
            if va != vb:
                mismatches.append(f"seed {seed} {col}: committed={va!r} regenerated={vb!r}")
        down += a["stuck"] == "1" and b["stuck"] == "0"
        up += a["stuck"] == "0" and b["stuck"] == "1"
        moved += a["stuck"] == b["stuck"] == "1" and a["first_I4"] != b["first_I4"]
    return {
        "seed_sets_differ": False,
        "mismatches": mismatches,
        "shared": shared,
        "n": len(old),
        "stuck_before": sum(r["stuck"] == "1" for r in old.values()),
        "stuck_after": sum(r["stuck"] == "1" for r in new.values()),
        "down": down,
        "up": up,
        "moved": moved,
        "added": [c for c in new_cols if c not in old_cols],
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("ref", help="git commit holding the originals")
    p.add_argument("csvs", nargs="+", help="regenerated CSVs (working copy)")
    p.add_argument("--out", help="also write the report to this file")
    args = p.parse_args(argv)

    lines = [
        f"### Regeneration check against {args.ref}",
        "",
        "Must match per seed: every shared column except stuck and first_I4 "
        "(violated compared without I4).",
        "",
        "| CSV | runs | must-match columns | mismatches | stuck before | stuck after "
        "| delta | 1->0 | 0->1 | first_I4 moved |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    details: list[str] = []
    failed = False
    for path in args.csvs:
        original = subprocess.run(
            ["git", "show", f"{args.ref}:{path}"],
            check=True, capture_output=True, text=True,
        ).stdout
        r = compare(read_rows(original), read_rows(Path(path).read_text()))
        name = Path(path).name
        if r["seed_sets_differ"]:
            failed = True
            lines.append(f"| {name} | - | - | seed sets differ | - | - | - | - | - | - |")
            continue
        failed |= bool(r["mismatches"])
        n_cols = len([c for c in r["shared"] if c not in MAY_CHANGE])
        delta = r["stuck_after"] - r["stuck_before"]
        lines.append(
            f"| {name} | {r['n']} | {n_cols} | {len(r['mismatches'])} "
            f"| {r['stuck_before']} | {r['stuck_after']} | {delta:+d} "
            f"| {r['down']} | {r['up']} | {r['moved']} |"
        )
        details += [f"{name}: {m}" for m in r["mismatches"][:10]]
    added = r.get("added", []) if args.csvs else []
    lines += ["", f"Columns added since {args.ref}: {', '.join(added) or 'none'}", ""]
    if details:
        lines += ["First mismatches:", "", *[f"- {d}" for d in details], ""]
    text = "\n".join(lines)
    print(text, end="")
    if args.out:
        Path(args.out).write_text(text)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
