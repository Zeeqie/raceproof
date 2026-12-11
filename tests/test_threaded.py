"""Threaded runner (E4) and its summary (E5).

These tests check mechanics and guarantees, not rates: thread interleaving
is not reproducible, so no test asserts how often the buggy mode breaks.
The one outcome asserted is "Fix A never breaks", which holds for every
interleaving (see test_fix_a_never_breaks_on_dynamodb_local).
"""

from __future__ import annotations

import csv
import gzip
import json
import sys
from pathlib import Path

import pytest

from raceproof.in_memory import InMemoryStore
from raceproof.store import Plan
from raceproof.threaded import (
    TimingStore,
    ThreadedConfig,
    confirmed_broken,
    run_threaded,
)

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
SHORT = dict(duration_s=0.3, slow_delay_ms=(5.0, 10.0))


def _import(name):
    sys.path.insert(0, str(SCRIPTS))
    try:
        return __import__(name)
    finally:
        sys.path.pop(0)


# --- confirmed_broken: the monitor's re-read ---


def test_confirmed_broken_when_endpoint_points_at_missing_plan():
    s = InMemoryStore()
    s.set_endpoint("ep-1", 4)  # plan 4 never stored
    assert confirmed_broken(s, "ep-1") is True


def test_not_broken_when_plan_exists_or_never_applied():
    s = InMemoryStore()
    s.put_plan(Plan(1, ("10.0.0.1",)))
    s.set_endpoint("ep-1", 1)
    assert confirmed_broken(s, "ep-1") is False
    assert confirmed_broken(s, "ep-2") is False  # generation 0


class _MovesBetweenReads(InMemoryStore):
    """The endpoint moves to a newer plan between the monitor's two reads."""

    def __init__(self):
        super().__init__()
        self.reads = 0

    def get_endpoint(self, endpoint):
        self.reads += 1
        if self.reads == 2:
            self.put_plan(Plan(9, ("10.0.0.9",)))
            self.set_endpoint(endpoint, 9)
        return super().get_endpoint(endpoint)


def test_not_confirmed_when_endpoint_moved_on():
    s = _MovesBetweenReads()
    s.set_endpoint("ep-1", 4)  # plan 4 missing at the first read...
    assert confirmed_broken(s, "ep-1") is False  # ...but ep-1 moved to 9


# --- TimingStore ---


def test_timing_store_records_ops_and_outcomes():
    t = TimingStore(InMemoryStore())
    t.put_plan(Plan(1, ("10.0.0.1",)))
    t.set_endpoint("ep-1", 1)
    assert t.set_endpoint_if_newer("ep-1", 2) is True
    assert t.set_endpoint_if_newer("ep-1", 2) is False
    assert t.delete_plan_if_unused(2, ["ep-1"]) is False  # ep-1 points at 2
    t.delete_plan(1)
    assert [(x.op, x.outcome) for x in t.timings] == [
        ("set_endpoint", "done"),
        ("set_endpoint_if_newer", "ok"),
        ("set_endpoint_if_newer", "rejected"),
        ("delete_plan_if_unused", "skipped"),
        ("delete_plan", "done"),
    ]
    assert all(x.micros >= 0 for x in t.timings)


# --- run_threaded: validation and mechanics (InMemoryStore) ---


def test_rejects_unknown_fix_and_slow_phase():
    with pytest.raises(ValueError, match="unknown fixes"):
        run_threaded(InMemoryStore(), 0, ThreadedConfig(fixes=frozenset({"Z"})))
    with pytest.raises(ValueError, match="slow_phase"):
        run_threaded(InMemoryStore(), 0, ThreadedConfig(slow_phase="sometimes"))


@pytest.mark.parametrize("phase", ["all", "after-check"])
def test_short_run_completes_and_reports(phase):
    r = run_threaded(InMemoryStore(), 7, ThreadedConfig(slow_phase=phase, **SHORT))
    assert r.seed == 7 and r.slow_phase == phase and r.fixes == ()
    assert r.slow_enactor in ("A", "B", "C")
    assert r.plans_published > 0 and r.passes > 0 and r.samples > 0
    assert r.wall_s >= 0.3
    assert {t.op for t in r.timings} <= {"set_endpoint", "delete_plan"}  # buggy ops only


def test_seed_fixes_slow_enactor_and_delay():
    a = run_threaded(InMemoryStore(), 3, ThreadedConfig(**SHORT))
    b = run_threaded(InMemoryStore(), 3, ThreadedConfig(**SHORT))
    assert (a.slow_enactor, a.slow_delay_ms) == (b.slow_enactor, b.slow_delay_ms)


def test_fixed_config_uses_conditional_ops():
    r = run_threaded(InMemoryStore(), 1, ThreadedConfig(fixes=frozenset({"A", "B"}), **SHORT))
    ops = {t.op for t in r.timings}
    assert "set_endpoint" not in ops and "delete_plan" not in ops
    assert "set_endpoint_if_newer" in ops


def test_thread_failure_is_raised():
    class Broken(InMemoryStore):
        def put_plan(self, plan):
            raise RuntimeError("boom")

    with pytest.raises(RuntimeError, match="a thread failed"):
        run_threaded(Broken(), 0, ThreadedConfig(**SHORT))


# --- DynamoDB Local ---


def test_fix_a_never_breaks_on_dynamodb_local(ddb_store):
    # Holds for every interleaving: with compare-and-set, an endpoint's
    # generation never goes down, and cleanup deletes only plans older than
    # what its own Enactor just applied to every endpoint.
    r = run_threaded(
        ddb_store, 0,
        ThreadedConfig(duration_s=1.0, fixes=frozenset({"A"}), slow_phase="after-check"),
    )
    assert not r.broke and not r.broken_at_end and not r.i2
    assert r.plans_published > 0 and r.passes > 0


# --- e4_summary ---


def _write_e4(tmp: Path) -> None:
    runs = [
        {"config": "none/after-check", "seed": "0", "broke": "1", "broken_at_end": "1",
         "i2": "1", "unconfirmed_samples": "2", "first_break_s": "0.500", "samples": "10",
         "mean_sample_ms": "20", "plans_published": "100", "passes": "50",
         "rejected_writes": "0", "skipped_deletes": "0", "wall_s": "3.0"},
        {"config": "none/after-check", "seed": "1", "broke": "0", "broken_at_end": "0",
         "i2": "0", "unconfirmed_samples": "0", "first_break_s": "", "samples": "12",
         "mean_sample_ms": "22", "plans_published": "110", "passes": "60",
         "rejected_writes": "0", "skipped_deletes": "0", "wall_s": "3.2"},
        {"config": "A/after-check", "seed": "0", "broke": "0", "broken_at_end": "0",
         "i2": "0", "unconfirmed_samples": "0", "first_break_s": "", "samples": "10",
         "mean_sample_ms": "20", "plans_published": "100", "passes": "50",
         "rejected_writes": "4", "skipped_deletes": "0", "wall_s": "3.0"},
    ]
    with open(tmp / "runs.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(runs[0]))
        w.writeheader()
        w.writerows(runs)
    lat = [
        ("none/after-check", 0, "set_endpoint", "done", 1000),
        ("none/after-check", 0, "set_endpoint", "done", 3000),
        ("A/after-check", 0, "set_endpoint_if_newer", "ok", 2000),
        ("A/after-check", 0, "set_endpoint_if_newer", "ok", 4000),
        ("A/after-check", 0, "set_endpoint_if_newer", "rejected", 6000),
    ]
    with gzip.open(tmp / "latency.csv.gz", "wt", newline="") as f:
        w = csv.writer(f)
        w.writerow(("config", "seed", "op", "outcome", "micros"))
        w.writerows(lat)
    (tmp / "environment.json").write_text(json.dumps({"python": "3.12", "threaded_config": {}}))


def test_percentile_nearest_rank():
    s = _import("e4_summary")
    assert s.percentile([5, 1, 3, 2, 4], 50) == 3
    assert s.percentile(list(range(1, 101)), 95) == 95
    assert s.percentile([7], 95) == 7


def test_e4_summary_tables(tmp_path):
    s = _import("e4_summary")
    _write_e4(tmp_path)
    md = s.render(tmp_path)
    assert "| none/after-check | 2 | 1/2 | 1/2 | 1/2 | 1/2 | 0.50 |" in md
    assert "| A/after-check | 1 | 0/1 | 0/1 | 0/1 | 0/1 | - |" in md
    # set_endpoint: mean 2 ms; set_endpoint_if_newer all: mean 4 ms, p50 4 ms
    assert "| set_endpoint | done | 2 | 2.00 | 1.00 | 3.00 | none/after-check |" in md
    assert "| set_endpoint_if_newer | all | 3 | 4.00 | 4.00 | 6.00 | A/after-check |" in md
    assert "| Fix A write | set_endpoint | set_endpoint_if_newer | 2.00 | 3.00 | 3.00 |" in md
    assert "| Fix B delete | delete_plan | delete_plan_if_unused | - | - | - |" in md
    assert "| A/after-check | 3 | 1 | 33.3 | 0 | 0 | - |" in md
    assert s.render(tmp_path) == md  # deterministic
