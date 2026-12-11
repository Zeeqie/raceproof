"""E4 on real DynamoDB: a small buggy vs Fix A demo on the Terraform tables.

Two targets, one code path:

  --target local   DynamoDB Local (free). Creates its own tables, measures
                   exactly which requests the AWS run would make: the cost
                   estimate is built from this (scripts/aws_cost.py).
  --target aws     Real DynamoDB. Costs money (tiny, see the estimate).
                   Refuses to start unless ALL of these hold:
                     - RACEPROOF_I_APPROVE_AWS=1
                     - RACEPROOF_AWS_ACCOUNT_ID matches the caller's account
                       (same check as Terraform's allowed_account_ids)
                     - --region is given explicitly
                     - both tables exist, are PAY_PER_REQUEST and are tagged
                       project=raceproof (created by terraform/, never here)
                   Never creates or deletes tables: it clears their items
                   before each run and after the last (D14).

`--target aws --preflight` builds the same client and checks the caller
through boto3 (one STS call, no DynamoDB requests, tables need not exist):
run it before `terraform apply`, with the same credentials as the demo.

Both targets stop before a run if the requests so far plus 1.5x the largest
run so far would pass --max-requests.

Configs: buggy and Fix A, both with the slow Enactor slow after its check
(D12), seeds interleaved like E4. Output (CSV layout as E4, so
scripts/e4_summary.py works on it):
  runs.csv, latency.csv.gz, environment.json (no account ID), requests.json

Usage:
  python scripts/aws_demo.py --target local --out-dir experiments/aws_demo/local_dry_run
  RACEPROOF_I_APPROVE_AWS=1 RACEPROOF_AWS_ACCOUNT_ID=... \\
    python scripts/aws_demo.py --target aws --region ap-southeast-1 \\
      --table-prefix raceproof-demo --out-dir experiments/aws_demo/aws
"""

from __future__ import annotations

import argparse
import csv
import datetime
import gzip
import json
import os
import platform
import sys
import time
import uuid
from collections import Counter
from pathlib import Path

LOCAL_ENDPOINT = "http://127.0.0.1:8000"
CONFIGS = (
    ("none/after-check", frozenset(), "after-check"),
    ("A/after-check", frozenset({"A"}), "after-check"),
)
DEFAULT_RUNS = 10
DEFAULT_DURATION = 3.0
DEFAULT_MAX_REQUESTS = 80_000  # above the local dry run (local_dry_run/requests.json) + margin; see cost_estimate.md


def _isolate_from_aws() -> None:
    """Local target: dummy credentials, never read ~/.aws."""
    os.environ.update({
        "AWS_ACCESS_KEY_ID": "dummy",
        "AWS_SECRET_ACCESS_KEY": "dummy",
        "AWS_DEFAULT_REGION": "us-east-1",
        "AWS_CONFIG_FILE": os.devnull,
        "AWS_SHARED_CREDENTIALS_FILE": os.devnull,
        "AWS_EC2_METADATA_DISABLED": "true",
    })
    for var in ("AWS_PROFILE", "AWS_SESSION_TOKEN", "AWS_DEFAULT_PROFILE"):
        os.environ.pop(var, None)


def _verify_caller(region: str) -> str:
    """Check the active credentials, through boto3 itself, belong to the
    approved account and are not the root user. Returns boto3's credential
    source (e.g. "env"); never the credentials. One STS call, no DynamoDB."""
    import boto3

    expected = os.environ.get("RACEPROOF_AWS_ACCOUNT_ID", "")
    if not (expected.isdigit() and len(expected) == 12):
        sys.exit("refusing: set RACEPROOF_AWS_ACCOUNT_ID to the 12-digit account you approved")
    ident = boto3.client("sts", region_name=region).get_caller_identity()
    if ident["Account"] != expected:
        sys.exit("refusing: the active credentials belong to a different account")
    if ident["Arn"].endswith(":root"):
        sys.exit("refusing: the active credentials are the account root user")
    creds = boto3.DEFAULT_SESSION.get_credentials() if boto3.DEFAULT_SESSION else None
    return creds.method if creds else "unknown"


def _check_aws_preconditions(store, region: str) -> None:
    if os.environ.get("RACEPROOF_I_APPROVE_AWS") != "1":
        sys.exit("refusing: set RACEPROOF_I_APPROVE_AWS=1 to run against real AWS (costs money)")
    _verify_caller(region)
    client = store._client
    for table in (store.plans_table, store.endpoints_table):
        desc = client.describe_table(TableName=table)["Table"]
        mode = desc.get("BillingModeSummary", {}).get("BillingMode")
        if mode != "PAY_PER_REQUEST":
            sys.exit(f"refusing: {table} billing mode is {mode}, expected PAY_PER_REQUEST")
        tags = {t["Key"]: t["Value"] for t in
                client.list_tags_of_resource(ResourceArn=desc["TableArn"]).get("Tags", [])}
        if tags.get("project") != "raceproof":
            sys.exit(f"refusing: {table} is not tagged project=raceproof (not a Terraform demo table)")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--target", choices=("local", "aws"), required=True)
    ap.add_argument("--region", help="required for --target aws")
    ap.add_argument("--table-prefix", default=None)
    ap.add_argument("--runs", type=int, default=DEFAULT_RUNS)
    ap.add_argument("--duration", type=float, default=DEFAULT_DURATION)
    ap.add_argument("--max-requests", type=int, default=DEFAULT_MAX_REQUESTS)
    ap.add_argument("--out-dir", type=Path)
    ap.add_argument("--preflight", action="store_true",
                    help="aws only: build the same client and check the caller through boto3, "
                         "then exit; no DynamoDB requests, tables need not exist")
    args = ap.parse_args(argv)
    if args.preflight and args.target != "aws":
        ap.error("--preflight is for --target aws")
    if not args.preflight and args.out_dir is None:
        ap.error("--out-dir is required")

    if args.target == "local":
        _isolate_from_aws()
    elif not args.region:
        ap.error("--target aws needs an explicit --region")
    elif not args.table_prefix:
        ap.error("--target aws needs --table-prefix (terraform output table_prefix)")

    # Imported after the environment is set for the local target.
    from raceproof.ddb_local import wait_until_ready
    from raceproof.dynamodb import DynamoDBStore
    from raceproof.runlog import LATENCY_COLUMNS, RUN_COLUMNS, latency_rows, progress, run_row
    from raceproof.threaded import ThreadedConfig, run_threaded

    if args.target == "local":
        if not wait_until_ready(LOCAL_ENDPOINT, timeout=10):
            sys.exit("DynamoDB Local is not answering; run `make ddb-up`")
        prefix = args.table_prefix or f"dry-{uuid.uuid4().hex[:8]}"
        store = DynamoDBStore(LOCAL_ENDPOINT, table_prefix=prefix)
        store.create_tables()
    else:
        prefix = args.table_prefix
        store = DynamoDBStore(None, region_name=args.region, table_prefix=prefix, allow_real_aws=True)
        if args.preflight:
            method = _verify_caller(args.region)
            print(f"preflight ok: boto3 credentials resolved (source: {method}); "
                  "account matches RACEPROOF_AWS_ACCOUNT_ID; not root; no DynamoDB requests made")
            return 0
        _check_aws_preconditions(store, args.region)

    args.out_dir.mkdir(parents=True, exist_ok=True)
    per_run: list[dict] = []
    items_cleared = 0
    total = args.runs * len(CONFIGS)
    t_start = time.monotonic()
    stopped_early = None
    try:
        items_cleared += store.clear_tables()
        with (
            open(args.out_dir / "runs.csv", "w", newline="") as runs_f,
            gzip.open(args.out_dir / "latency.csv.gz", "wt", newline="") as lat_f,
        ):
            runs_w, lat_w = csv.writer(runs_f), csv.writer(lat_f)
            runs_w.writerow(RUN_COLUMNS)
            lat_w.writerow(LATENCY_COLUMNS)
            done = 0
            for seed in range(args.runs):
                for label, fixes, phase in CONFIGS:
                    used = sum(store.request_counts.values())
                    largest = max((sum(r["requests"].values()) for r in per_run), default=0)
                    if used + 1.5 * largest > args.max_requests:
                        stopped_early = f"request cap {args.max_requests}: {used} used, next run could need {1.5 * largest:.0f}"
                        break
                    before = store.request_counts.copy()
                    r = run_threaded(store, seed, ThreadedConfig(
                        duration_s=args.duration, fixes=fixes, slow_phase=phase))
                    cleared = store.clear_tables()  # empty tables for the next run
                    items_cleared += cleared
                    per_run.append({"config": label, "seed": seed, "items_cleared": cleared,
                                    "requests": dict(store.request_counts - before)})
                    runs_w.writerow(run_row(label, r))
                    lat_w.writerows(latency_rows(label, r))
                    done += 1
                    print(progress(done, total, label, r), flush=True)
                if stopped_early:
                    break
    finally:
        if args.target == "local":
            store.delete_tables()
        else:
            items_cleared += store.clear_tables()  # leave the tables empty

    totals = Counter()
    for r in per_run:
        totals.update(r["requests"])
    summary = {
        "target": args.target,
        "region": args.region if args.target == "aws" else "local",
        "runs_completed": len(per_run),
        "runs_planned": total,
        "stopped_early": stopped_early,
        "items_cleared_total": items_cleared,
        "requests_by_operation_all_calls": dict(sorted(store.request_counts.items())),
        "requests_by_operation_in_runs": dict(sorted(totals.items())),
        "per_run": per_run,
    }
    (args.out_dir / "requests.json").write_text(json.dumps(summary, indent=2) + "\n")
    import boto3
    (args.out_dir / "environment.json").write_text(json.dumps({
        "date_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "target": args.target,
        "region": summary["region"],
        "os": platform.platform(),
        "python": platform.python_version(),
        "boto3": boto3.__version__,
        "runs_per_config": args.runs,
        "duration_s": args.duration,
        "configs": [c[0] for c in CONFIGS],
        "max_requests": args.max_requests,
    }, indent=2) + "\n")
    print(f"{len(per_run)}/{total} runs in {time.monotonic() - t_start:.0f} s; "
          f"{sum(store.request_counts.values())} requests -> {args.out_dir}")
    if stopped_early:
        print(f"stopped early: {stopped_early}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
