"""Store contract: the same tests run against every backend.

DynamoDB runs against DynamoDB Local only. If it is not reachable these
tests are skipped with a reason; with RACEPROOF_REQUIRE_DDB=1 (make
test-ddb) they fail instead. Credentials are dummies set in the fixture;
~/.aws is never read.
"""

from __future__ import annotations

import os
import socket
import uuid
from urllib.parse import urlparse

import pytest

from raceproof.in_memory import InMemoryStore
from raceproof.store import Plan

DDB_ENDPOINT = os.environ.get("RACEPROOF_DDB_ENDPOINT", "http://127.0.0.1:8000")
REQUIRE_DDB = os.environ.get("RACEPROOF_REQUIRE_DDB") == "1"
EPS = ["ep-1", "ep-2", "ep-3"]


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


def _ddb_store():
    try:
        from raceproof.dynamodb import DynamoDBStore
    except ImportError as e:
        _unavailable(f"boto3 not installed: {e}")
    u = urlparse(DDB_ENDPOINT)
    try:
        socket.create_connection((u.hostname, u.port), timeout=0.5).close()
    except OSError as e:
        _unavailable(f"{DDB_ENDPOINT} unreachable: {e}")
    s = DynamoDBStore(DDB_ENDPOINT, table_prefix=f"t-{uuid.uuid4().hex[:12]}")
    s.create_tables()
    return s


@pytest.fixture(params=["memory", "dynamodb"])
def store(request):
    if request.param == "memory":
        yield InMemoryStore()
        return
    s = _ddb_store()
    try:
        yield s
    finally:
        s.delete_tables()


def plan(g: int) -> Plan:
    return Plan(generation=g, ips=(f"10.0.0.{g}",))


# --- plans ---


def test_empty_store(store):
    assert store.latest_generation() == 0
    assert store.list_generations() == []
    assert store.get_plan(1) is None


def test_put_and_get_plan(store):
    store.put_plan(plan(1))
    assert store.get_plan(1) == plan(1)


def test_plan_with_no_ips_round_trips(store):
    store.put_plan(Plan(generation=1, ips=()))
    assert store.get_plan(1) == Plan(generation=1, ips=())


def test_latest_and_list_ignore_insert_order(store):
    for g in (3, 1, 2):
        store.put_plan(plan(g))
    assert store.latest_generation() == 3
    assert store.list_generations() == [1, 2, 3]


def test_delete_plan_is_idempotent(store):
    store.put_plan(plan(1))
    store.delete_plan(1)
    store.delete_plan(1)  # second delete must not raise
    store.delete_plan(99)  # never existed: no-op
    assert store.get_plan(1) is None
    assert store.latest_generation() == 0


# --- endpoints ---


def test_unknown_endpoint_has_generation_zero(store):
    assert store.get_endpoint("dns.example").active_generation == 0


def test_set_endpoint_is_unconditional(store):
    store.set_endpoint("dns.example", 5)
    store.set_endpoint("dns.example", 2)  # goes backwards: the buggy behaviour
    assert store.get_endpoint("dns.example").active_generation == 2


# --- Fix A: set_endpoint_if_newer ---


def test_set_if_newer_accepts_higher_generation(store):
    assert store.set_endpoint_if_newer("ep-1", 1) is True  # never applied
    assert store.set_endpoint_if_newer("ep-1", 2) is True
    assert store.get_endpoint("ep-1").active_generation == 2


def test_set_if_newer_rejects_equal_generation(store):
    store.set_endpoint("ep-1", 2)
    assert store.set_endpoint_if_newer("ep-1", 2) is False
    assert store.get_endpoint("ep-1").active_generation == 2


def test_set_if_newer_rejects_older_generation(store):
    store.set_endpoint("ep-1", 3)
    assert store.set_endpoint_if_newer("ep-1", 1) is False
    assert store.get_endpoint("ep-1").active_generation == 3


# --- Fix B: delete_plan_if_unused ---


def test_delete_if_unused_deletes_unused_plan(store):
    store.put_plan(plan(1))
    store.put_plan(plan(2))
    store.set_endpoint("ep-1", 2)
    assert store.delete_plan_if_unused(1, EPS) is True
    assert store.get_plan(1) is None


def test_delete_if_unused_keeps_plan_in_use_by_any_endpoint(store):
    store.put_plan(plan(1))
    store.put_plan(plan(2))
    store.set_endpoint("ep-1", 2)
    store.set_endpoint("ep-3", 1)
    assert store.delete_plan_if_unused(1, EPS) is False
    assert store.get_plan(1) == plan(1)


def test_never_applied_endpoint_does_not_block_delete(store):
    # ep-2 and ep-3 have no item at all; only ep-1 has a generation.
    store.put_plan(plan(1))
    store.set_endpoint("ep-1", 2)
    assert store.delete_plan_if_unused(1, EPS) is True
    assert store.get_plan(1) is None


def test_delete_if_unused_of_missing_plan_is_a_no_op(store):
    assert store.delete_plan_if_unused(7, EPS) is True
    assert store.list_generations() == []


def test_delete_if_unused_only_checks_the_endpoints_it_is_given(store):
    store.put_plan(plan(1))
    store.set_endpoint("other", 1)
    assert store.delete_plan_if_unused(1, EPS) is True  # "other" not listed


def test_delete_if_unused_tolerates_duplicate_endpoints(store):
    store.put_plan(plan(1))
    store.set_endpoint("ep-1", 1)
    assert store.delete_plan_if_unused(1, ["ep-1", "ep-1", "ep-2"]) is False
    assert store.get_plan(1) == plan(1)


# --- DynamoDB only: transaction size limit (D8) ---


@pytest.fixture
def ddb_store():
    s = _ddb_store()
    try:
        yield s
    finally:
        s.delete_tables()


def test_ddb_conditional_delete_accepts_99_endpoints(ddb_store):
    ddb_store.put_plan(plan(1))
    eps = [f"ep-{i}" for i in range(99)]
    assert ddb_store.delete_plan_if_unused(1, eps) is True


def test_ddb_conditional_delete_rejects_100_endpoints(ddb_store):
    ddb_store.put_plan(plan(1))
    eps = [f"ep-{i}" for i in range(100)]
    with pytest.raises(ValueError, match="at most 99"):
        ddb_store.delete_plan_if_unused(1, eps)
    assert ddb_store.get_plan(1) == plan(1)


# --- DynamoDB safety guard (no network needed) ---


@pytest.mark.parametrize("url", [
    None,
    "",
    "https://dynamodb.us-east-1.amazonaws.com",
    "http://dynamodb.us-east-1.amazonaws.com",
    "https://localhost:8000",
    "http://localhost.example.com:8000",
    "http://10.0.0.5:8000",
])
def test_guard_refuses_non_local_endpoints(url):
    dynamodb = pytest.importorskip("raceproof.dynamodb", reason="boto3 not installed")
    with pytest.raises(ValueError, match="refusing endpoint"):
        dynamodb.DynamoDBStore(url)


@pytest.mark.parametrize("url", ["http://localhost:8000", "http://127.0.0.1:8000"])
def test_guard_accepts_local_endpoints_with_dummy_credentials(url):
    dynamodb = pytest.importorskip("raceproof.dynamodb", reason="boto3 not installed")
    s = dynamodb.DynamoDBStore(url)  # no network call at construction
    creds = s._client._request_signer._credentials
    assert (creds.access_key, creds.secret_key) == ("local", "local")


def test_guard_allows_real_aws_only_when_explicit():
    dynamodb = pytest.importorskip("raceproof.dynamodb", reason="boto3 not installed")
    # Constructs a client object only; no request is sent.
    dynamodb.DynamoDBStore(None, allow_real_aws=True)
