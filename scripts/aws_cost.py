"""Cost estimate for the AWS demo, from measured request counts and official prices.

Inputs (all committed under experiments/aws_demo/):
  local_dry_run/requests.json  requests per operation, measured by
                               `scripts/aws_demo.py --target local` (same code,
                               configs and run count as the AWS run)
  local_dry_run/runs.csv       plans published per run (bounds Scan size)
  prices.json                  on-demand request prices for the region: a
                               snapshot of two SKUs from the AWS Price List
                               API offer file named in its "source" field
                               (read 2026-12-11)

No network calls: everything comes from committed files and the constants
below. Writes cost_estimate.md with every step of the arithmetic, and, once
the AWS run exists, aws/cost_from_requests.md: its own counted requests
priced with the same rules.

Units per request (DynamoDB docs, read-write-operations.html and the
on-demand pricing page), taking the costlier reading where the docs are
silent:
  GetItem (strongly consistent, item < 4 KB)   1 RRU
  Scan (strongly consistent)                   ceil(bytes evaluated / 4 KB) RRU, at least 1;
                                               bytes bounded by max plans per run x 64 B
  PutItem / UpdateItem / DeleteItem (< 1 KB)   1 WRU; a failed condition and a
                                               delete of a missing item also counted as 1 WRU
  BatchWriteItem                               1 WRU per item deleted (items_cleared_total)
  TransactWriteItems                           2 WRU per action (none in this demo's configs)
  CreateTable / DeleteTable / DescribeTable    control plane: not billed per request

Usage:
  python scripts/aws_cost.py [--dir experiments/aws_demo]
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from pathlib import Path

USD_TO_MYR = 4.176
USD_TO_MYR_SOURCE = "Bank Negara Malaysia selling rate, read 2026-12-11"
PLAN_ITEM_BYTES = 64  # upper bound: "generation" + number + "ips" + one IPv4 string
WRITE_OPS = ("PutItem", "UpdateItem", "DeleteItem", "BatchWriteItem", "TransactWriteItems")
CONTROL_OPS = ("CreateTable", "DeleteTable", "DescribeTable", "ListTagsOfResource")


def price_run(run_dir: Path, prices: dict) -> dict:
    """Units and USD for one run directory's requests.json + runs.csv."""
    req = json.loads((run_dir / "requests.json").read_text())
    with open(run_dir / "runs.csv", newline="") as f:
        max_plans = max(int(r["plans_published"]) for r in csv.DictReader(f))
    rru = float(prices["read_request_unit"]["usd"])
    wru = float(prices["write_request_unit"]["usd"])
    counts = req["requests_by_operation_all_calls"]
    items_cleared = req["items_cleared_total"]
    scan_rru = max(1, math.ceil(max_plans * PLAN_ITEM_BYTES / 4096))

    rows = []  # (operation, requests, units each, units, kind)
    for op, n in counts.items():
        if op == "GetItem":
            rows.append((op, n, "1", n, "RRU"))
        elif op == "Scan":
            rows.append((op, n, str(scan_rru), n * scan_rru, "RRU"))
        elif op == "BatchWriteItem":
            rows.append((op, n, f"{items_cleared} items total", items_cleared, "WRU"))
        elif op == "TransactWriteItems":
            rows.append((op, n, "2 x actions", None, "WRU"))
        elif op in WRITE_OPS:
            rows.append((op, n, "1", n, "WRU"))
        elif op in CONTROL_OPS:
            rows.append((op, n, "0 (control plane)", 0, "-"))
        else:
            raise SystemExit(f"no unit rule for {op}")
    if any(r[3] is None for r in rows):
        raise SystemExit("TransactWriteItems present: add per-action counts before estimating")

    total_rru = sum(r[3] for r in rows if r[4] == "RRU")
    total_wru = sum(r[3] for r in rows if r[4] == "WRU")
    return {
        "req": req, "rows": rows, "max_plans": max_plans, "scan_rru": scan_rru,
        "rru": rru, "wru": wru, "total_rru": total_rru, "total_wru": total_wru,
        "usd_r": total_rru * rru, "usd_w": total_wru * wru,
        "usd": total_rru * rru + total_wru * wru,
        "total_requests": sum(counts.values()),
    }


def _units_lines(c: dict, prices: dict) -> list[str]:
    myr = USD_TO_MYR
    out = ["| Operation | requests | units each | units | type |", "|---|---|---|---|---|"]
    for op, n, each, units, kind in sorted(c["rows"]):
        out.append(f"| {op} | {n} | {each} | {units} | {kind} |")
    out += [
        "",
        f"Scan units: at most {c['max_plans']} plans in a run x {PLAN_ITEM_BYTES} B = "
        f"{c['max_plans'] * PLAN_ITEM_BYTES} B, ceil(/4096) = {c['scan_rru']} RRU per Scan.",
        "",
        "| Item | Value |",
        "|---|---|",
        f"| Price per RRU ({prices['region']}, on-demand Standard) | {prices['read_request_unit']['usd']} USD |",
        f"| Price per WRU | {prices['write_request_unit']['usd']} USD |",
        f"| Price source | AWS Price List API, `{prices['source']}` (publicationDate {prices['publicationDate']}) |",
        f"| Reads | {c['total_rru']} RRU x {c['rru']} = {c['usd_r']:.6f} USD |",
        f"| Writes | {c['total_wru']} WRU x {c['wru']} = {c['usd_w']:.6f} USD |",
        f"| **Total** | **{c['usd']:.6f} USD = {c['usd'] * myr:.4f} MYR** |",
        f"| USD->MYR | {myr} ({USD_TO_MYR_SOURCE}) |",
    ]
    return out


def render(d: Path) -> str:
    prices = json.loads((d / "prices.json").read_text())
    c = price_run(d / "local_dry_run", prices)
    myr = USD_TO_MYR
    cap = json.loads((d / "local_dry_run" / "environment.json").read_text())["max_requests"]
    worst_units = 25  # every capped request billed as a full 25-item batch write
    worst_usd = cap * worst_units * c["wru"]
    out = [
        "### AWS demo cost estimate",
        "",
        f"Requests measured by the local dry run (`{c['req']['runs_completed']}` runs, "
        f"same code and configs as the AWS run): **{c['total_requests']}**. Real DynamoDB "
        "adds network latency to every call, so the AWS run makes fewer requests "
        "in the same time: these counts are an upper bound.",
        "",
    ]
    out += _units_lines(c, prices)
    out += [
        f"| Storage | under 1 MB for under an hour; first 25 GB-month is 0 USD in the same price list |",
        "",
        f"Hard ceiling: the demo stops before exceeding `--max-requests {cap}`. Even if every "
        f"one of those requests were billed as a full 25-item batch write: {cap} x "
        f"{worst_units} WRU x {c['wru']} = {worst_usd:.4f} USD = {worst_usd * myr:.4f} MYR.",
    ]
    return "\n".join(out) + "\n"


def render_measured(d: Path) -> str:
    """The AWS run's own request counts, priced with the same rules."""
    prices = json.loads((d / "prices.json").read_text())
    est = price_run(d / "local_dry_run", prices)
    c = price_run(d / "aws", prices)
    out = [
        "### AWS demo: cost from the run's own request counts",
        "",
        f"Requests counted by the AWS run itself (`{c['req']['runs_completed']}` of "
        f"`{c['req']['runs_planned']}` runs, stopped early: `{c['req']['stopped_early']}`): "
        f"**{c['total_requests']}**, against **{est['total_requests']}** in the local dry "
        f"run ({100 * c['total_requests'] / est['total_requests']:.1f}%). Same unit rules "
        "as the estimate. This is a calculation from counted requests, not the AWS bill.",
        "",
    ]
    out += _units_lines(c, prices)
    out += [
        f"| Estimate (local dry run, upper bound) | {est['usd']:.6f} USD = {est['usd'] * USD_TO_MYR:.4f} MYR |",
    ]
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dir", type=Path, default=Path("experiments/aws_demo"))
    args = ap.parse_args(argv)
    (args.dir / "cost_estimate.md").write_text(render(args.dir))
    print(f"wrote {args.dir / 'cost_estimate.md'}")
    if (args.dir / "aws" / "requests.json").exists():
        (args.dir / "aws" / "cost_from_requests.md").write_text(render_measured(args.dir))
        print(f"wrote {args.dir / 'aws' / 'cost_from_requests.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
