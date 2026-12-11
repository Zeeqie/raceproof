"""E4 (real backend) and E5 (cost of the fix) on DynamoDB Local.

For seed in 0..runs-1, runs every config once on fresh tables, configs
interleaved (seed 0: all configs, seed 1: all configs, ...), so slow drift
in DynamoDB Local (JVM warm-up, garbage collection) spreads over every
config instead of landing on one.

Writes to --out-dir:
  runs.csv          one row per run (E4)
  latency.csv.gz    one row per timed write/delete call (E5)
  environment.json  machine, Python, boto3, image, parameters

Not reproducible run by run: the seed fixes delays and blocked-write draws,
but thread interleaving is decided by the OS and the backend (see
src/raceproof/threaded.py). Local only: refuses any endpoint that is not
http://localhost or http://127.0.0.1, and uses dummy credentials.

Usage: python scripts/e4.py --runs 40 --duration 3 --out-dir experiments/e4
"""

from __future__ import annotations

import os

# Before boto3 is imported: dummy credentials, no AWS config or credentials
# file, no instance metadata. ~/.aws is never read.
os.environ.update({
    "AWS_ACCESS_KEY_ID": "dummy",
    "AWS_SECRET_ACCESS_KEY": "dummy",
    "AWS_DEFAULT_REGION": "us-east-1",
    "AWS_CONFIG_FILE": os.devnull,
    "AWS_SHARED_CREDENTIALS_FILE": os.devnull,
    "AWS_EC2_METADATA_DISABLED": "true",
})
for _var in ("AWS_PROFILE", "AWS_SESSION_TOKEN", "AWS_DEFAULT_PROFILE"):
    os.environ.pop(_var, None)

import argparse  # noqa: E402
import csv  # noqa: E402
import datetime  # noqa: E402
import gzip  # noqa: E402
import json  # noqa: E402
import platform  # noqa: E402
import re  # noqa: E402
import subprocess  # noqa: E402
import sys  # noqa: E402
import time  # noqa: E402
import uuid  # noqa: E402
from dataclasses import asdict  # noqa: E402
from pathlib import Path  # noqa: E402

import boto3  # noqa: E402
import botocore  # noqa: E402

from raceproof.ddb_local import wait_until_ready  # noqa: E402
from raceproof.dynamodb import DynamoDBStore, is_local_endpoint  # noqa: E402
from raceproof.threaded import ThreadedConfig, run_threaded  # noqa: E402

# (label, fixes, slow_phase). Buggy under both delay models (D12); fixes
# under "after-check", where the bug fires. A+B is there so E5 has
# delete_plan_if_unused timings: Fix A alone never calls it.
CONFIGS = (
    ("none/all", frozenset(), "all"),
    ("none/after-check", frozenset(), "after-check"),
    ("A/after-check", frozenset({"A"}), "after-check"),
    ("A+B/after-check", frozenset({"A", "B"}), "after-check"),
)

RUN_COLUMNS = (
    "config", "seed", "fixes", "slow_phase", "duration_s", "slow_enactor",
    "slow_delay_ms", "wall_s", "samples", "mean_sample_ms", "broke",
    "first_break_s", "broken_samples", "unconfirmed_samples", "i2",
    "broken_at_end", "plans_published", "passes", "rejected_writes",
    "skipped_deletes", "self_heals",
)
LATENCY_COLUMNS = ("config", "seed", "op", "outcome", "micros")


def _run(cmd: list[str]) -> str | None:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=10, check=True).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None


def environment(args: argparse.Namespace, config: ThreadedConfig) -> dict:
    compose = Path("docker-compose.yml").read_text() if Path("docker-compose.yml").exists() else ""
    m = re.search(r"image:\s*(\S+)", compose)
    params = asdict(config)
    params.pop("fixes")
    params.pop("slow_phase")
    return {
        "date_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "os": platform.platform(),
        "machine": platform.machine(),
        "cpu": _run(["sysctl", "-n", "machdep.cpu.brand_string"]) or platform.processor(),
        "cpu_count": os.cpu_count(),
        "python": platform.python_version(),
        "boto3": boto3.__version__,
        "botocore": botocore.__version__,
        "dynamodb_local_image": m.group(1) if m else None,
        "docker_server": _run(["docker", "version", "--format", "{{.Server.Version}}"]),
        "endpoint": args.endpoint,
        "runs_per_config": args.runs,
        "configs": [label for label, _, _ in CONFIGS],
        "threaded_config": params,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--runs", type=int, default=40)
    ap.add_argument("--duration", type=float, default=3.0)
    ap.add_argument("--endpoint", default="http://127.0.0.1:8000")
    ap.add_argument("--out-dir", type=Path, default=Path("experiments/e4"))
    args = ap.parse_args(argv)

    if not is_local_endpoint(args.endpoint):
        ap.error(f"refusing {args.endpoint!r}: E4 runs on DynamoDB Local only")
    if not wait_until_ready(args.endpoint, timeout=10):
        print(f"DynamoDB Local is not answering on {args.endpoint}; run `make ddb-up`", file=sys.stderr)
        return 1
    args.out_dir.mkdir(parents=True, exist_ok=True)

    base = ThreadedConfig(duration_s=args.duration)
    (args.out_dir / "environment.json").write_text(json.dumps(environment(args, base), indent=2) + "\n")

    total = args.runs * len(CONFIGS)
    t_start = time.monotonic()
    with (
        open(args.out_dir / "runs.csv", "w", newline="") as runs_f,
        gzip.open(args.out_dir / "latency.csv.gz", "wt", newline="") as lat_f,
    ):
        runs_w = csv.writer(runs_f)
        lat_w = csv.writer(lat_f)
        runs_w.writerow(RUN_COLUMNS)
        lat_w.writerow(LATENCY_COLUMNS)
        done = 0
        for seed in range(args.runs):
            for label, fixes, phase in CONFIGS:
                cfg = ThreadedConfig(duration_s=args.duration, fixes=fixes, slow_phase=phase)
                store = DynamoDBStore(args.endpoint, table_prefix=f"e4-{uuid.uuid4().hex[:12]}")
                store.create_tables()
                try:
                    r = run_threaded(store, seed, cfg)
                finally:
                    store.delete_tables()
                runs_w.writerow([
                    label, r.seed, "+".join(r.fixes) or "none", r.slow_phase, r.duration_s,
                    r.slow_enactor, f"{r.slow_delay_ms:.1f}", f"{r.wall_s:.3f}", r.samples,
                    f"{r.mean_sample_ms:.2f}", int(r.broke),
                    "" if r.first_break_s is None else f"{r.first_break_s:.3f}",
                    r.broken_samples, r.unconfirmed_samples, int(r.i2), int(r.broken_at_end),
                    r.plans_published, r.passes, r.rejected_writes, r.skipped_deletes, r.self_heals,
                ])
                for t in r.timings:
                    lat_w.writerow([label, r.seed, t.op, t.outcome, t.micros])
                done += 1
                print(
                    f"[{done:>3}/{total}] seed={seed:<3} {label:<17} broke={int(r.broke)} "
                    f"end={int(r.broken_at_end)} i2={int(r.i2)} rejected={r.rejected_writes} "
                    f"wall={r.wall_s:.2f}s",
                    flush=True,
                )
    print(f"{total} runs in {time.monotonic() - t_start:.0f} s -> {args.out_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
