import pytest

from raceproof.enactor import Enactor
from raceproof.in_memory import InMemoryStore
from raceproof.planner import Planner
from raceproof.resolver import resolve
from tests.scenarios import full_outage

EPS = ["ep-1", "ep-2", "ep-3"]


def run_to_end(steps) -> int:
    """Drive a generator to completion; return how many times it yielded."""
    return sum(1 for _ in steps)


def store_with_plans(n: int) -> tuple[InMemoryStore, Planner]:
    s = InMemoryStore()
    p = Planner(s)
    for g in range(1, n + 1):
        p.publish([f"10.0.0.{g}"])
    return s, p


def test_cleanup_deletes_only_plans_older_than_threshold():
    s, _ = store_with_plans(5)
    steps = run_to_end(Enactor("B", s, EPS, cleanup_keep=2).run())
    # applied 5, keep 2 -> delete generations < 3
    assert s.list_generations() == [3, 4, 5]
    # read + check + 3 writes + list + 2 deletes
    assert steps == 2 + 3 + 1 + 2


def test_cleanup_disabled_by_default_deletes_nothing():
    s, _ = store_with_plans(5)
    steps = run_to_end(Enactor("B", s, EPS).run())
    assert s.list_generations() == [1, 2, 3, 4, 5]
    assert steps == 5  # unchanged from the no-cleanup Enactor


def test_cleanup_keep_zero_keeps_only_applied_plan():
    s, _ = store_with_plans(3)
    run_to_end(Enactor("B", s, EPS, cleanup_keep=0).run())
    assert s.list_generations() == [3]


def test_negative_cleanup_keep_is_rejected():
    with pytest.raises(ValueError):
        Enactor("B", InMemoryStore(), EPS, cleanup_keep=-1)


def test_full_outage_stale_write_plus_cleanup():
    """The postmortem, end to end.

    A passes its one-time check for gen 1 and stalls. B applies gen 3 and
    starts cleanup (keep=1 -> delete < 2). B is paused after listing plans.
    A wakes and writes gen 1 everywhere. B resumes and deletes plan 1, which
    is now the ACTIVE plan on every endpoint. Every endpoint resolves to no
    IPs: I1 (>=1 IP) and I3 (active plan never deleted) are violated.
    """
    s, p = store_with_plans(1)

    a = Enactor("A", s, EPS).run()
    next(a)  # A reads latest = 1
    next(a)  # A checks ep-1: 0 < 1, will write gen 1

    p.publish(["10.0.0.2"])
    p.publish(["10.0.0.3"])

    b = Enactor("B", s, EPS, cleanup_keep=1).run()
    next(b)  # B reads latest = 3
    next(b)  # B checks ep-1: 0 < 3
    next(b)  # B writes ep-1 = 3
    next(b)  # B writes ep-2 = 3
    next(b)  # B writes ep-3 = 3
    next(b)  # B lists plans [1, 2, 3]; paused before deleting
    assert [resolve(s, ep) for ep in EPS] == [("10.0.0.3",)] * 3  # healthy

    run_to_end(a)  # slow A writes gen 1 to every endpoint (I2: 3 -> 1)
    assert [s.get_endpoint(ep).active_generation for ep in EPS] == [1, 1, 1]
    assert [resolve(s, ep) for ep in EPS] == [("10.0.0.1",)] * 3  # still up

    run_to_end(b)  # B deletes plan 1: age-only, no live check
    assert s.get_plan(1) is None
    assert [s.get_endpoint(ep).active_generation for ep in EPS] == [1, 1, 1]
    assert [resolve(s, ep) for ep in EPS] == [(), (), ()]  # OUTAGE


def test_after_outage_every_pass_aborts_stuck():
    """I4: no Enactor can roll forward, even when a newer plan appears."""
    s, p, _ = full_outage()
    p.publish(["10.0.0.4"])  # a fresh plan does not help
    for _ in range(5):
        for name in ("A", "B", "C"):
            run_to_end(Enactor(name, s, EPS).run())

    assert [s.get_endpoint(ep).active_generation for ep in EPS] == [1, 1, 1]
    assert [resolve(s, ep) for ep in EPS] == [(), (), ()]
