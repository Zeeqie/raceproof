"""Fixes A (conditional write), B (conditional delete), C (self-heal).

Expected outcomes below were observed by running the code, not assumed.
"""

import pytest

from raceproof.checker import applied_generations, check
from raceproof.enactor import Enactor
from raceproof.in_memory import InMemoryStore
from raceproof.planner import Planner
from raceproof.sim import simulate
from tests.scenarios import EPS, full_outage


def ids(store, history):
    return [v.invariant for v in check(store, EPS, history)]


def store_with_plans(n: int) -> tuple[InMemoryStore, Planner]:
    s = InMemoryStore()
    p = Planner(s)
    for g in range(1, n + 1):
        p.publish([f"10.0.0.{g}"])
    return s, p


# --- Store: conditional operations ---


def test_set_if_newer_accepts_higher_generation():
    s = InMemoryStore()
    assert s.set_endpoint_if_newer("ep-1", 1) is True
    assert s.set_endpoint_if_newer("ep-1", 2) is True
    assert s.get_endpoint("ep-1").active_generation == 2


def test_set_if_newer_rejects_equal_generation():
    s = InMemoryStore()
    s.set_endpoint("ep-1", 2)
    assert s.set_endpoint_if_newer("ep-1", 2) is False
    assert s.get_endpoint("ep-1").active_generation == 2


def test_set_if_newer_rejects_older_generation():
    s = InMemoryStore()
    s.set_endpoint("ep-1", 3)
    assert s.set_endpoint_if_newer("ep-1", 1) is False
    assert s.get_endpoint("ep-1").active_generation == 3


def test_delete_if_unused_deletes_unused_plan():
    s, _ = store_with_plans(2)
    s.set_endpoint("ep-1", 2)
    assert s.delete_plan_if_unused(1, EPS) is True
    assert s.get_plan(1) is None


def test_delete_if_unused_keeps_plan_in_use_by_any_endpoint():
    s, _ = store_with_plans(2)
    s.set_endpoint("ep-1", 2)
    s.set_endpoint("ep-3", 1)
    assert s.delete_plan_if_unused(1, EPS) is False
    assert s.get_plan(1) is not None


def test_delete_if_unused_only_checks_the_endpoints_it_is_given():
    s, _ = store_with_plans(1)
    s.set_endpoint("other", 1)
    assert s.delete_plan_if_unused(1, EPS) is True  # "other" not listed


# --- Enactor: validation ---


def test_unknown_fix_is_rejected():
    with pytest.raises(ValueError):
        Enactor("A", InMemoryStore(), EPS, fixes=frozenset({"Z"}))


def test_keep_newest_must_be_positive():
    with pytest.raises(ValueError):
        Enactor("A", InMemoryStore(), EPS, keep_newest=0)


# --- Fix A ---


def test_fix_a_rejected_write_stops_pass_and_skips_cleanup():
    s, p = store_with_plans(1)
    a_enactor = Enactor("A", s, EPS, cleanup_keep=0, fixes=frozenset("A"))
    a = a_enactor.run()
    next(a)  # read latest = 1
    next(a)  # check ep-1 = 0 < 1
    p.publish(["10.0.0.2"])
    p.publish(["10.0.0.3"])
    for _ in Enactor("B", s, EPS, fixes=frozenset("A")).run():
        pass
    ops = list(a)
    assert ops == ["write-if-newer ep-1=1 REJECTED"]  # no more writes, no cleanup
    assert applied_generations(s, EPS) == {"ep-1": 3, "ep-2": 3, "ep-3": 3}
    assert a_enactor.rejected_writes == 1
    assert s.list_generations() == [1, 2, 3]


def test_fix_a_on_full_outage_prevents_everything():
    ops: list[str] = []
    s, _, history = full_outage(frozenset("A"), ops=ops)
    assert "A: write-if-newer ep-1=1 REJECTED" in ops
    assert applied_generations(s, EPS) == {"ep-1": 3, "ep-2": 3, "ep-3": 3}
    assert s.list_generations() == [2, 3]  # plan 1 deleted, safely: unused
    assert ids(s, history) == []


# --- Fix B ---


def test_fix_b_keeps_newest_n_plans():
    s, _ = store_with_plans(5)
    for _ in Enactor("B", s, EPS, cleanup_keep=0, fixes=frozenset("B"), keep_newest=3).run():
        pass
    assert s.list_generations() == [3, 4, 5]  # buggy keep=0 would leave [5]


def test_fix_b_on_full_outage_conditional_delete_skips_active_plan():
    # keep_newest=1 so plan 1 is not protected by keep_newest: only the
    # conditional delete stands between it and deletion.
    ops: list[str] = []
    s, _, history = full_outage(frozenset("B"), keep_newest=1, ops=ops)
    assert ops[-1] == "B: delete-if-unused plan 1 SKIPPED (in use)"
    assert s.list_generations() == [1, 2, 3]
    # The stale write still lands: B does not stop I2, only I1/I3.
    assert ids(s, history) == ["I2", "I2", "I2"]


def test_fix_b_on_full_outage_default_keep_newest_protects_plan():
    ops: list[str] = []
    s, _, history = full_outage(frozenset("B"), ops=ops)  # keep_newest=3
    assert not any("delete" in op for op in ops)  # nothing even attempted
    assert s.list_generations() == [1, 2, 3]
    assert ids(s, history) == ["I2", "I2", "I2"]


def test_fix_b_alone_cannot_stop_a_write_after_delete():
    # Seed 8, Fix B only: plan 6 is deleted while unused, then the slow
    # Enactor A (blocked on ep-2 for ~100 steps) writes ep-2=6.
    r = simulate(8, fixes=frozenset("B"))
    ops = {e.step: (e.actor, e.op) for e in r.trace}
    assert ops[85] == ("C", "delete-if-unused plan 6 ok")
    assert ops[175] == ("A", "write ep-2=6")
    assert dict(r.first_step_by_invariant)["I1"] == 175


# --- Fix C ---


def test_fix_c_self_heals_missing_current_plan():
    s, p = store_with_plans(1)
    for _ in Enactor("A", s, EPS).run():
        pass
    p.publish(["10.0.0.2"])
    s.delete_plan(1)
    e = Enactor("A", s, EPS, fixes=frozenset("C"))
    ops = list(e.run())
    assert ops[2] == "read plan 1 MISSING -> self-heal"
    assert applied_generations(s, EPS) == {"ep-1": 2, "ep-2": 2, "ep-3": 2}
    assert e.self_heals == 1


def test_fix_c_on_full_outage_does_not_prevent_but_recovers():
    s, _, history = full_outage(frozenset("C"))
    assert ids(s, history) == ["I1", "I2", "I3"] * 3  # outage still happens
    for _ in Enactor("X", s, EPS, fixes=frozenset("C")).run():  # one pass
        pass
    assert applied_generations(s, EPS) == {"ep-1": 3, "ep-2": 3, "ep-3": 3}
    assert ids(s, history) == []


# --- All fixes ---


def test_all_fixes_on_full_outage():
    s, _, history = full_outage(frozenset("ABC"))
    assert applied_generations(s, EPS) == {"ep-1": 3, "ep-2": 3, "ep-3": 3}
    assert s.list_generations() == [1, 2, 3]  # keep_newest=3 kept plan 1
    assert ids(s, history) == []


# --- Pinned seed 8 under each configuration (observed values) ---

SEED8 = {
    "": ((("I1", 86), ("I2", 75), ("I3", 86), ("I4", 97)), (0, 0, 0)),
    "A": ((), (16, 0, 0)),
    "B": ((("I1", 175), ("I2", 75), ("I3", 175)), (0, 2, 0)),
    "C": ((("I1", 86), ("I2", 75), ("I3", 86)), (0, 0, 3)),
    "AB": ((), (14, 0, 0)),
    "AC": ((), (13, 0, 2)),
    "BC": ((("I1", 175), ("I2", 75), ("I3", 175)), (0, 3, 2)),
    "ABC": ((), (14, 0, 0)),
}


@pytest.mark.parametrize("fixes", list(SEED8))
def test_seed_8_outcome_per_fix_set(fixes):
    firsts, counts = SEED8[fixes]
    r = simulate(8, fixes=frozenset(fixes))
    assert r.fixes == tuple(sorted(fixes))
    assert r.first_step_by_invariant == firsts
    assert (r.rejected_writes, r.skipped_deletes, r.self_heals) == counts


def test_fix_c_heal_can_be_triggered_by_a_stale_read():
    # Seed 8, A+C: no endpoint ever breaks, yet 2 heals are counted. Slow A
    # read ep-1=6 long ago; plan 6 was later deleted safely, so A's
    # "current plan" read finds it missing. Its CAS writes are then
    # rejected. self_heals counts heal attempts, not outages repaired.
    r = simulate(8, fixes=frozenset("AC"))
    assert r.violated == ()
    heals = [e for e in r.trace if e.op.endswith("-> self-heal")]
    assert [(e.step, e.actor, e.op) for e in heals][0] == (
        182, "A", "read plan 6 MISSING -> self-heal",
    )


def test_buggy_mode_unchanged_by_fix_plumbing():
    r = simulate(8)
    assert r.fixes == ()
    assert (r.rejected_writes, r.skipped_deletes, r.self_heals) == (0, 0, 0)
    assert not any("-if-" in e.op or "self-heal" in e.op for e in r.trace)
