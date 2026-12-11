"""Compare a regenerated E1 CSV with the committed original, seed by seed.

  python scripts/compare_e1.py experiments/e1_buggy.csv 5f743db

Reads the original from git (`git show REF:PATH`), so the committed file is
the reference even after the working copy is overwritten. Exits 1 on any
mismatch.
"""

from __future__ import annotations

import argparse
import csv
import io
import subprocess
import sys
from pathlib import Path

KEY_COLUMNS = ("broke", "stuck", "first_I1", "first_I2", "first_I3", "first_I4")


def read_rows(text: str) -> dict[str, dict[str, str]]:
    return {r["seed"]: r for r in csv.DictReader(io.StringIO(text))}


def compare(
    old: dict[str, dict[str, str]], new: dict[str, dict[str, str]]
) -> tuple[list[str], list[str]]:
    """Return (key-column mismatches, other shared-column mismatches)."""
    problems: list[str] = []
    if old.keys() != new.keys():
        problems.append(
            f"seed sets differ: only old {sorted(old.keys() - new.keys(), key=int)[:10]}, "
            f"only new {sorted(new.keys() - old.keys(), key=int)[:10]}"
        )
    shared_cols = [c for c in next(iter(old.values())) if c in next(iter(new.values()))]
    other: list[str] = []
    for seed in sorted(old.keys() & new.keys(), key=int):
        for col in shared_cols:
            a, b = old[seed][col], new[seed][col]
            if a != b:
                msg = f"seed {seed} {col}: committed={a!r} regenerated={b!r}"
                (problems if col in KEY_COLUMNS else other).append(msg)
    return problems, other


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("csv", help="regenerated CSV (working copy)")
    p.add_argument("ref", help="git commit holding the original")
    args = p.parse_args(argv)

    original = subprocess.run(
        ["git", "show", f"{args.ref}:{args.csv}"],
        check=True, capture_output=True, text=True,
    ).stdout
    old, new = read_rows(original), read_rows(Path(args.csv).read_text())
    problems, other = compare(old, new)

    shared = [c for c in next(iter(old.values())) if c in next(iter(new.values()))]
    print(f"{args.csv}: committed@{args.ref} rows={len(old)}, regenerated rows={len(new)}")
    print(f"key columns compared: {', '.join(KEY_COLUMNS)}")
    print(f"key-column mismatches: {len(problems)}")
    for m in problems[:20]:
        print(f"  {m}")
    print(f"other shared columns compared: {len(shared) - len(KEY_COLUMNS)}; mismatches: {len(other)}")
    for m in other[:20]:
        print(f"  {m}")
    added = [c for c in next(iter(new.values())) if c not in shared]
    print(f"columns added since {args.ref}: {', '.join(added) or 'none'}")
    return 1 if problems or other else 0


if __name__ == "__main__":
    sys.exit(main())
