"""Shared fixtures: an AWS-free environment and DynamoDB Local stores.

Every test runs with dummy credentials and region and with the AWS config
and credentials files pointed at paths that do not exist, so ~/.aws is never
read. DynamoDB tests use DynamoDB Local only: if it does not answer they
are skipped with a reason, or fail when RACEPROOF_REQUIRE_DDB=1 (make
test-ddb).
"""

from __future__ import annotations

import os
import uuid

import pytest

from raceproof.ddb_local import is_ready

DDB_ENDPOINT = os.environ.get("RACEPROOF_DDB_ENDPOINT", "http://127.0.0.1:8000")
REQUIRE_DDB = os.environ.get("RACEPROOF_REQUIRE_DDB") == "1"


@pytest.fixture(autouse=True)
def isolated_aws_env(monkeypatch, tmp_path):
    """Dummy credentials and region; point config files at nothing."""
    for var in ("AWS_PROFILE", "AWS_SESSION_TOKEN", "AWS_DEFAULT_PROFILE"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "dummy")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "dummy")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    monkeypatch.setenv("AWS_CONFIG_FILE", str(tmp_path / "no-config"))
    monkeypatch.setenv("AWS_SHARED_CREDENTIALS_FILE", str(tmp_path / "no-credentials"))
    monkeypatch.setenv("AWS_EC2_METADATA_DISABLED", "true")


def _unavailable(reason: str):
    if REQUIRE_DDB:
        pytest.fail(f"DynamoDB Local required (RACEPROOF_REQUIRE_DDB=1): {reason}")
    pytest.skip(f"DynamoDB Local not available ({reason}); run `make ddb-up`")


@pytest.fixture
def ddb_store(isolated_aws_env):
    """A DynamoDBStore on DynamoDB Local with fresh, uniquely named tables."""
    try:
        from raceproof.dynamodb import DynamoDBStore
    except ImportError as e:
        _unavailable(f"boto3 not installed: {e}")
    # HTTP answer, not just an open port (docs/incidents.md INC-3).
    if not is_ready(DDB_ENDPOINT, timeout=0.5):
        _unavailable(f"{DDB_ENDPOINT} did not answer HTTP")
    s = DynamoDBStore(DDB_ENDPOINT, table_prefix=f"t-{uuid.uuid4().hex[:12]}")
    s.create_tables()
    try:
        yield s
    finally:
        s.delete_tables()
