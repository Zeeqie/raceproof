import pytest

from raceproof.checker import Violation, applied_generations, check
from raceproof.enactor import Enactor
from raceproof.in_memory import InMemoryStore
from raceproof.planner import Planner
from raceproof.store import Plan
from tests.scenarios import EPS, full_outage

EP = ["ep-1"]


def ids(violations: list[Violation]) -> list[str]:
    return [v.invariant for v in violations]


# --- negatives ---


def test_healthy_store_has_no_violations():
    s = InMemoryStore()
    p = Planner(s)
    history = []
    for g in (1, 2):
        p.publish([f"10.0.0.{g}"])
        for _ in Enactor("A", s, EPS).run():
            history.append(applied_generations(s, EPS))
    assert check(s, EPS, history, recovery_passes=10) == []


def test_never_applied_endpoints_are_not_violations():
    s = InMemoryStore()
    Planner(s).publish(["10.0.0.1"])
    assert check(s, EPS, [], recovery_passes=10) == []


def test_empty_store_has_no_violations():
    assert check(InMemoryStore(), EPS, []) == []


# --- each invariant ---


def test_i1_alone_active_plan_has_no_ips():
    s = InMemoryStore()
    s.put_plan(Plan(generation=1, ips=()))
    s.set_endpoint("ep-1", 1)
    assert check(s, EP, []) == [
        Violation("I1", "ep-1", "active generation 1 resolves to no IPs")
    ]


def test_i2_alone_generation_went_backwards():
    s = InMemoryStore()
    s.put_plan(Plan(generation=1, ips=("10.0.0.1",)))
    s.set_endpoint("ep-1", 1)
    history = [{"ep-1": 1}, {"ep-1": 3}]
    assert check(s, EP, history) == [
        Violation("I2", "ep-1", "generation 1 < previously seen 3")
    ]


def test_i3_missing_active_plan_also_breaks_i1():
    # I3 cannot occur alone here: a missing plan always resolves to no IPs.
    s = InMemoryStore()
    s.set_endpoint("ep-1", 2)
    assert ids(check(s, EP, [])) == ["I1", "I3"]


def test_i4_raised_once_recovery_passes_reach_k():
    s = InMemoryStore()
    s.set_endpoint("ep-1", 2)
    assert "I4" not in ids(check(s, EP, [], recovery_passes=2, k=3))
    assert ids(check(s, EP, [], recovery_passes=3, k=3)) == ["I1", "I3", "I4"]


def test_i4_not_raised_for_backwards_but_healthy_endpoint():
    s = InMemoryStore()
    s.put_plan(Plan(generation=1, ips=("10.0.0.1",)))
    s.set_endpoint("ep-1", 1)
    assert ids(check(s, EP, [{"ep-1": 3}], recovery_passes=9, k=3)) == ["I2"]


def test_k_must_be_positive():
    with pytest.raises(ValueError):
        check(InMemoryStore(), EP, [], k=0)


# --- end to end ---


def test_outage_then_stuck_violates_all_four_invariants():
    k = 3
    s, _, history = full_outage()
    assert ids(check(s, EPS, history, recovery_passes=0, k=k)) == [
        "I1", "I2", "I3",
    ] * 3

    for _ in range(k):  # recovery passes: every one aborts
        for name in ("A", "B", "C"):
            for _ in Enactor(name, s, EPS).run():
                history.append(applied_generations(s, EPS))

    violations = check(s, EPS, history, recovery_passes=k, k=k)
    assert ids(violations) == ["I1", "I2", "I3", "I4"] * 3
    assert [v.endpoint for v in violations] == [ep for ep in EPS for _ in range(4)]


def test_check_is_deterministic_and_read_only():
    s, _, history = full_outage()
    before = (s.list_generations(), applied_generations(s, EPS))
    first = check(s, EPS, history, recovery_passes=3)
    second = check(s, EPS, history, recovery_passes=3)
    assert first == second
    assert (s.list_generations(), applied_generations(s, EPS)) == before


def test_recovery_passes_can_be_given_per_endpoint():
    s = InMemoryStore()
    s.set_endpoint("ep-1", 2)  # broken: plan 2 missing
    s.set_endpoint("ep-2", 2)  # broken too
    v = check(s, ["ep-1", "ep-2"], [], recovery_passes={"ep-1": 3, "ep-2": 1}, k=3)
    assert [(x.invariant, x.endpoint) for x in v if x.invariant == "I4"] == [("I4", "ep-1")]


def test_missing_endpoint_in_mapping_counts_as_zero_passes():
    s = InMemoryStore()
    s.set_endpoint("ep-1", 2)
    assert "I4" not in ids(check(s, EP, [], recovery_passes={}, k=1))
