"""Summarise E4 (real backend) and E5 (cost of the fix) from raw E4 output.

Reads runs.csv, latency.csv.gz and environment.json from an E4 output
directory and writes markdown tables. Deterministic: the same raw files
always give the same summary.

Percentiles use the nearest-rank method: p-th percentile of n sorted values
is the value at rank ceil(p/100 * n).

Usage: python scripts/e4_summary.py experiments/e4 --out experiments/e4/summary.md
"""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import math
import statistics
import sys
from collections import defaultdict
from pathlib import Path

PAIRS = (
    ("set_endpoint", "set_endpoint_if_newer", "Fix A write"),
    ("delete_plan", "delete_plan_if_unused", "Fix B delete"),
)


def percentile(values: list[float], p: float) -> float:
    s = sorted(values)
    if not s:
        raise ValueError("no values")
    return s[max(0, math.ceil(p / 100 * len(s)) - 1)]


def ms(micros: float) -> str:
    return f"{micros / 1000:.2f}"


def read_runs(path: Path) -> list[dict[str, str]]:
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def read_latency(path: Path) -> list[dict[str, str]]:
    with gzip.open(path, "rt", newline="") as f:
        return list(csv.DictReader(f))


def config_order(rows: list[dict[str, str]]) -> list[str]:
    return list(dict.fromkeys(r["config"] for r in rows))


def e4_table(runs: list[dict[str, str]]) -> list[str]:
    out = [
        "| Config | runs | broke | broken at end | I2 | runs with unconfirmed samples "
        "| first break s (median) | samples/run (mean) | sample gap ms (mean) "
        "| plans/run (mean) | passes/run (mean) | rejected writes/run (mean) "
        "| skipped deletes/run (mean) | wall s/run (mean) |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for cfg in config_order(runs):
        rs = [r for r in runs if r["config"] == cfg]
        n = len(rs)

        def count(col: str) -> str:
            return f"{sum(int(r[col]) for r in rs)}/{n}"

        def mean(col: str, fmt: str = "{:.1f}") -> str:
            return fmt.format(statistics.fmean(float(r[col]) for r in rs))

        firsts = [float(r["first_break_s"]) for r in rs if r["first_break_s"]]
        out.append(
            f"| {cfg} | {n} | {count('broke')} | {count('broken_at_end')} | {count('i2')} "
            f"| {sum(1 for r in rs if int(r['unconfirmed_samples']) > 0)}/{n} "
            f"| {f'{statistics.median(firsts):.2f}' if firsts else '-'} "
            f"| {mean('samples')} | {mean('mean_sample_ms')} | {mean('plans_published')} "
            f"| {mean('passes')} | {mean('rejected_writes')} | {mean('skipped_deletes')} "
            f"| {mean('wall_s', '{:.2f}')} |"
        )
    return out


def backend_label(env: dict) -> str:
    """Which backend the latencies come from, from environment.json."""
    if env.get("target") == "aws":
        return f"AWS DynamoDB ({env.get('region')})"
    return "DynamoDB Local"


def e5_tables(lat: list[dict[str, str]], backend: str = "DynamoDB Local") -> list[str]:
    by_key: dict[tuple[str, str], list[int]] = defaultdict(list)
    by_op: dict[str, list[int]] = defaultdict(list)
    sources: dict[str, list[str]] = defaultdict(list)
    for r in lat:
        us = int(r["micros"])
        by_key[(r["op"], r["outcome"])].append(us)
        by_op[r["op"]].append(us)
        if r["config"] not in sources[r["op"]]:
            sources[r["op"]].append(r["config"])

    out = [
        f"#### Latency per call (ms), {backend}",
        "",
        "| Operation | outcome | calls | mean | p50 | p95 | from configs |",
        "|---|---|---|---|---|---|---|",
    ]
    for op in ("set_endpoint", "set_endpoint_if_newer", "delete_plan", "delete_plan_if_unused"):
        keys = sorted(k for k in by_key if k[0] == op)
        rows = [(op, k[1], by_key[k]) for k in keys]
        if len(keys) > 1:
            rows.append((op, "all", by_op[op]))
        for name, outcome, v in rows:
            out.append(
                f"| {name} | {outcome} | {len(v)} | {ms(statistics.fmean(v))} "
                f"| {ms(percentile(v, 50))} | {ms(percentile(v, 95))} "
                f"| {', '.join(sources[op])} |"
            )

    out += [
        "",
        "#### Extra latency of the conditional operation (all outcomes)",
        "",
        "| Fix | unconditional | conditional | mean diff ms | p50 diff ms | p95 diff ms |",
        "|---|---|---|---|---|---|",
    ]
    for plain, cond, label in PAIRS:
        if not by_op.get(plain) or not by_op.get(cond):
            out.append(f"| {label} | {plain} | {cond} | - | - | - |")
            continue
        a, b = by_op[plain], by_op[cond]
        out.append(
            f"| {label} | {plain} | {cond} "
            f"| {ms(statistics.fmean(b) - statistics.fmean(a))} "
            f"| {ms(percentile(b, 50) - percentile(a, 50))} "
            f"| {ms(percentile(b, 95) - percentile(a, 95))} |"
        )

    out += [
        "",
        "#### Rejections (Fix A) and skipped deletes (Fix B)",
        "",
        "| Config | conditional writes | rejected | rejected % | conditional deletes | skipped | skipped % |",
        "|---|---|---|---|---|---|---|",
    ]
    for cfg in config_order(lat):
        rs = [r for r in lat if r["config"] == cfg]
        w = [r for r in rs if r["op"] == "set_endpoint_if_newer"]
        d = [r for r in rs if r["op"] == "delete_plan_if_unused"]
        if not w and not d:
            continue
        wr = sum(r["outcome"] == "rejected" for r in w)
        ds = sum(r["outcome"] == "skipped" for r in d)
        out.append(
            f"| {cfg} | {len(w)} | {wr} | {f'{100 * wr / len(w):.1f}' if w else '-'} "
            f"| {len(d)} | {ds} | {f'{100 * ds / len(d):.1f}' if d else '-'} |"
        )
    return out


def render(out_dir: Path) -> str:
    runs = read_runs(out_dir / "runs.csv")
    lat = read_latency(out_dir / "latency.csv.gz")
    env = json.loads((out_dir / "environment.json").read_text())

    lines = ["### E4/E5 environment", "", "| Item | Value |", "|---|---|"]
    for key in ("date_utc", "os", "machine", "cpu", "cpu_count", "python", "boto3",
                "botocore", "dynamodb_local_image", "docker_server", "endpoint",
                "runs_per_config", "target", "region", "duration_s", "max_requests"):
        if key in env:  # fields a run did not record are left out, not shown as None
            lines.append(f"| {key} | `{env[key]}` |")
    for key, value in env.get("threaded_config", {}).items():
        lines.append(f"| {key} | `{value}` |")
    lines += ["", "### E4 (real backend): per config", ""]
    lines += e4_table(runs)
    lines += ["", "### E5 (cost of the fix)", ""]
    lines += e5_tables(lat, backend_label(env))
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("out_dir", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    args.out.write_text(render(args.out_dir))
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
