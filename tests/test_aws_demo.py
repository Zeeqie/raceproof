"""AWS demo guards and cost arithmetic. No network, no AWS: every refusal
under test happens before any request is sent (tests/conftest.py also
points the AWS config at nothing and sets dummy credentials)."""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"


def _import(name):
    sys.path.insert(0, str(SCRIPTS))
    try:
        return __import__(name)
    finally:
        sys.path.pop(0)


# --- aws_demo refusals ---


def test_aws_target_needs_region(tmp_path):
    demo = _import("aws_demo")
    with pytest.raises(SystemExit):
        demo.main(["--target", "aws", "--table-prefix", "raceproof-demo", "--out-dir", str(tmp_path)])


def test_aws_target_needs_table_prefix(tmp_path):
    demo = _import("aws_demo")
    with pytest.raises(SystemExit):
        demo.main(["--target", "aws", "--region", "ap-southeast-1", "--out-dir", str(tmp_path)])


def test_aws_target_refuses_without_approval(tmp_path, monkeypatch):
    demo = _import("aws_demo")
    monkeypatch.delenv("RACEPROOF_I_APPROVE_AWS", raising=False)
    with pytest.raises(SystemExit, match="RACEPROOF_I_APPROVE_AWS=1"):
        demo.main(["--target", "aws", "--region", "ap-southeast-1",
                   "--table-prefix", "raceproof-demo", "--out-dir", str(tmp_path)])
    assert not (tmp_path / "runs.csv").exists()


@pytest.mark.parametrize("account", [None, "", "123", "abcdefghijkl"])
def test_aws_target_refuses_without_valid_account_id(tmp_path, monkeypatch, account):
    demo = _import("aws_demo")
    monkeypatch.setenv("RACEPROOF_I_APPROVE_AWS", "1")
    if account is None:
        monkeypatch.delenv("RACEPROOF_AWS_ACCOUNT_ID", raising=False)
    else:
        monkeypatch.setenv("RACEPROOF_AWS_ACCOUNT_ID", account)
    with pytest.raises(SystemExit, match="RACEPROOF_AWS_ACCOUNT_ID"):
        demo.main(["--target", "aws", "--region", "ap-southeast-1",
                   "--table-prefix", "raceproof-demo", "--out-dir", str(tmp_path)])


def test_preflight_refuses_without_valid_account_id(monkeypatch):
    demo = _import("aws_demo")
    monkeypatch.delenv("RACEPROOF_AWS_ACCOUNT_ID", raising=False)
    with pytest.raises(SystemExit, match="RACEPROOF_AWS_ACCOUNT_ID"):
        demo.main(["--target", "aws", "--region", "ap-southeast-1",
                   "--table-prefix", "raceproof-demo", "--preflight"])


def test_preflight_only_for_aws_target():
    demo = _import("aws_demo")
    with pytest.raises(SystemExit):
        demo.main(["--target", "local", "--preflight"])


class _FakeSTS:
    def __init__(self, account, arn):
        self._ident = {"Account": account, "Arn": arn}

    def get_caller_identity(self):
        return self._ident


@pytest.mark.parametrize("account,arn,message", [
    ("222222222222", "arn:aws:iam::222222222222:user/x", "different account"),
    ("111111111111", "arn:aws:iam::111111111111:root", "root user"),
])
def test_verify_caller_refuses_wrong_account_and_root(monkeypatch, account, arn, message):
    import boto3

    demo = _import("aws_demo")
    monkeypatch.setenv("RACEPROOF_AWS_ACCOUNT_ID", "111111111111")
    monkeypatch.setattr(boto3, "client", lambda *a, **k: _FakeSTS(account, arn))
    with pytest.raises(SystemExit, match=message):
        demo._verify_caller("ap-southeast-1")


def test_verify_caller_accepts_matching_iam_user(monkeypatch):
    import boto3

    demo = _import("aws_demo")
    monkeypatch.setenv("RACEPROOF_AWS_ACCOUNT_ID", "111111111111")
    monkeypatch.setattr(boto3, "client",
                        lambda *a, **k: _FakeSTS("111111111111", "arn:aws:iam::111111111111:user/x"))
    assert isinstance(demo._verify_caller("ap-southeast-1"), str)


def test_demo_cap_covers_the_committed_dry_run():
    demo = _import("aws_demo")
    dry = json.loads((SCRIPTS.parent / "experiments/aws_demo/local_dry_run/requests.json").read_text())
    largest = max(sum(r["requests"].values()) for r in dry["per_run"])
    assert dry["runs_completed"] == dry["runs_planned"] and dry["stopped_early"] is None
    assert sum(dry["requests_by_operation_all_calls"].values()) + 1.5 * largest <= demo.DEFAULT_MAX_REQUESTS


# --- aws_cost arithmetic ---


def _fixture(d: Path) -> None:
    (d / "local_dry_run").mkdir(parents=True)
    (d / "local_dry_run" / "requests.json").write_text(json.dumps({
        "runs_completed": 2, "items_cleared_total": 30,
        "requests_by_operation_all_calls": {
            "GetItem": 1000, "Scan": 100, "PutItem": 50, "UpdateItem": 40,
            "DeleteItem": 10, "BatchWriteItem": 2, "CreateTable": 2,
        },
    }))
    (d / "local_dry_run" / "environment.json").write_text(json.dumps({"max_requests": 1000}))
    with open(d / "local_dry_run" / "runs.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["config", "plans_published"])
        w.writerows([["x", 100], ["y", 70]])
    (d / "prices.json").write_text(json.dumps({
        "source": "test", "publicationDate": "test", "region": "ap-southeast-1",
        "read_request_unit": {"usd": "0.0000001"}, "write_request_unit": {"usd": "0.000001"},
    }))


def test_cost_arithmetic(tmp_path):
    cost = _import("aws_cost")
    _fixture(tmp_path)
    md = cost.render(tmp_path)
    # Scan: 100 plans x 64 B = 6400 B -> 2 RRU each; reads 1000 + 200 = 1200 RRU
    assert "| Scan | 100 | 2 | 200 | RRU |" in md
    assert "| Reads | 1200 RRU x 1e-07 = 0.000120 USD |" in md
    # Writes: 50 + 40 + 10 + 30 batch items = 130 WRU
    assert "| BatchWriteItem | 2 | 30 items total | 30 | WRU |" in md
    assert "| Writes | 130 WRU x 1e-06 = 0.000130 USD |" in md
    assert "**0.000250 USD = 0.0010 MYR**" in md  # x 4.176, rounded
    assert "| CreateTable | 2 | 0 (control plane) | 0 | - |" in md
    # ceiling: 1000 requests x 25 WRU x 1e-6 = 0.025 USD
    assert "= 0.0250 USD = 0.1044 MYR" in md  # 0.025 x 4.176
    assert "Bank Negara Malaysia selling rate, read 2026-12-11" in md


def test_cost_makes_no_network_calls(tmp_path, monkeypatch):
    import socket
    import subprocess

    def refuse(*a, **k):
        raise AssertionError("network or subprocess call")

    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(subprocess, "run", refuse)
    cost = _import("aws_cost")
    _fixture(tmp_path)
    cost.render(tmp_path)


def test_cost_refuses_unknown_operation(tmp_path):
    cost = _import("aws_cost")
    _fixture(tmp_path)
    p = tmp_path / "local_dry_run" / "requests.json"
    d = json.loads(p.read_text())
    d["requests_by_operation_all_calls"]["Query"] = 1
    p.write_text(json.dumps(d))
    with pytest.raises(SystemExit, match="no unit rule for Query"):
        cost.render(tmp_path)


def test_measured_cost_uses_same_rules_and_compares_to_estimate(tmp_path):
    import shutil

    cost = _import("aws_cost")
    _fixture(tmp_path)
    shutil.copytree(tmp_path / "local_dry_run", tmp_path / "aws")
    req = json.loads((tmp_path / "aws" / "requests.json").read_text())
    req.update(runs_planned=2, stopped_early=None)
    req["requests_by_operation_all_calls"] = {"GetItem": 100, "PutItem": 10}
    req["items_cleared_total"] = 0
    (tmp_path / "aws" / "requests.json").write_text(json.dumps(req))
    md = cost.render_measured(tmp_path)
    # 100 RRU x 1e-7 + 10 WRU x 1e-6 = 0.00002 USD; 110 of 1204 requests
    assert "**110**, against **1204** in the local dry run (9.1%)" in md
    assert "**0.000020 USD = 0.0001 MYR**" in md
    assert "| Estimate (local dry run, upper bound) | 0.000250 USD" in md
