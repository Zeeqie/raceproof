"""Build the E2 ablation table from one simulator CSV per configuration.

  python scripts/ablation.py experiments/e2/*.csv [--out ablation.md]

Every number in the output is computed here from the CSVs. Each CSV must
hold exactly one configuration (fixes + keep_newest) and the same run
settings (seeds, steps, endpoints, k, cleanup_keep) as the others.

Columns:
  broke                 runs with any I1 or I3 violation
  stuck                 runs where one endpoint stayed broken for k passes (I4)
  broken at end         runs with some endpoint broken after the last step
  I2                    runs where a generation went backwards
  rejected writes       sum over runs of Fix A compare-and-set rejections
  skipped deletes       sum over runs of Fix B deletes refused (plan in use)
  heal attempts         sum over runs of Fix C self-heal passes
  stale-pointer writes  sum over runs of endpoint writes that left the
                        endpoint pointing at an already-deleted plan
  heal stale writes     the subset of those made during a Fix C heal pass
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import sys
from pathlib import Path

ORDER = ["", "A", "B", "C", "A+B", "A+C", "B+C", "A+B+C"]
SETTINGS = ("steps", "endpoints", "k", "cleanup_keep")


def _one(rows: list[dict[str, str]], col: str, path: str) -> str:
    vals = {r[col] for r in rows}
    if len(vals) != 1:
        raise ValueError(f"{path}: column {col!r} is not constant: {sorted(vals)}")
    return vals.pop()


def label(fixes: str, keep_newest: str) -> str:
    name = fixes or "none (buggy)"
    if "B" in fixes and keep_newest != "3":
        name += f" (keep_newest={keep_newest})"
    return name


def load(path: str) -> dict:
    raw = Path(path).read_bytes()
    rows = list(csv.DictReader(raw.decode().splitlines()))
    if not rows:
        raise ValueError(f"{path}: no rows")
    fixes = _one(rows, "fixes", path)
    keep_newest = _one(rows, "keep_newest", path)
    n = len(rows)

    def total(col: str) -> int:
        return sum(int(r[col]) for r in rows)

    return {
        "path": path,
        "sha256": hashlib.sha256(raw).hexdigest(),
        "fixes": fixes,
        "keep_newest": keep_newest,
        "label": label(fixes, keep_newest),
        "settings": tuple(_one(rows, c, path) for c in SETTINGS),
        "seeds": sorted(int(r["seed"]) for r in rows),
        "n": n,
        "broke": sum(r["broke"] == "1" for r in rows),
        "stuck": sum(r["stuck"] == "1" for r in rows),
        "at_end": sum(r["broken_at_end"] == "1" for r in rows),
        "i2": sum(r["first_I2"] != "" for r in rows),
        "rejected": total("rejected_writes"),
        "skipped": total("skipped_deletes"),
        "heals": total("self_heals"),
        "stale": total("stale_pointer_writes"),
        "heal_stale": total("heal_stale_writes"),
    }


def _sort_key(c: dict) -> tuple:
    pos = ORDER.index(c["fixes"]) if c["fixes"] in ORDER else len(ORDER)
    return (pos, c["keep_newest"] != "3", c["keep_newest"], c["fixes"])


def build(paths: list[str]) -> str:
    configs = sorted((load(p) for p in paths), key=_sort_key)
    first = configs[0]
    for c in configs[1:]:
        if c["settings"] != first["settings"] or c["seeds"] != first["seeds"]:
            raise ValueError(f"{c['path']}: settings or seeds differ from {first['path']}")

    steps, endpoints, k, cleanup_keep = first["settings"]
    seeds = first["seeds"]
    lines = [
        "### E2 ablation",
        "",
        f"Seeds {seeds[0]}-{seeds[-1]} ({first['n']} runs per config), steps {steps}, "
        f"endpoints {endpoints}, k {k}, cleanup_keep {cleanup_keep}.",
        "",
        "| Config | broke | stuck | broken at end | I2 | rejected writes "
        "| skipped deletes | heal attempts | stale-pointer writes | heal stale writes |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for c in configs:
        n = c["n"]
        lines.append(
            f"| {c['label']} | {c['broke']}/{n} | {c['stuck']}/{n} | {c['at_end']}/{n} "
            f"| {c['i2']}/{n} | {c['rejected']} | {c['skipped']} | {c['heals']} "
            f"| {c['stale']} | {c['heal_stale']} |"
        )
    lines += ["", "| CSV | sha256 |", "|---|---|"]
    for c in configs:
        lines.append(f"| {Path(c['path']).name} | `{c['sha256']}` |")
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("csvs", nargs="+")
    p.add_argument("--out", help="also write the table to this file")
    args = p.parse_args(argv)
    text = build(args.csvs)
    print(text, end="")
    if args.out:
        Path(args.out).write_text(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
