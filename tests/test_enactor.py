from raceproof.enactor import Enactor
from raceproof.in_memory import InMemoryStore
from raceproof.planner import Planner

EPS = ["ep-1", "ep-2", "ep-3"]


def applied(store: InMemoryStore) -> list[int]:
    return [store.get_endpoint(ep).active_generation for ep in EPS]


def run_to_end(steps) -> int:
    """Drive a generator to completion; return how many times it yielded."""
    return sum(1 for _ in steps)


def test_applies_latest_plan_to_every_endpoint():
    s = InMemoryStore()
    Planner(s).publish(["10.0.0.1"])
    steps = run_to_end(Enactor("A", s, EPS).run())
    assert applied(s) == [1, 1, 1]
    # 1 read + 1 check + 3 writes, one yield after each
    assert steps == 5


def test_no_plan_published_writes_nothing():
    s = InMemoryStore()
    run_to_end(Enactor("A", s, EPS).run())
    assert applied(s) == [0, 0, 0]


def test_empty_endpoint_list_is_a_no_op():
    s = InMemoryStore()
    Planner(s).publish(["10.0.0.1"])
    assert run_to_end(Enactor("A", s, []).run()) == 0


def test_already_up_to_date_stops_after_check():
    s = InMemoryStore()
    Planner(s).publish(["10.0.0.1"])
    s.set_endpoint("ep-1", 1)  # only the first endpoint is checked
    run_to_end(Enactor("A", s, EPS).run())
    assert applied(s) == [1, 0, 0]


def test_blocked_endpoint_retries_with_same_generation():
    s = InMemoryStore()
    p = Planner(s)
    p.publish(["10.0.0.1"])

    blocked_polls = {"ep-2": 2}  # ep-2 refuses the first 2 attempts

    def is_blocked(ep: str) -> bool:
        if blocked_polls.get(ep, 0) > 0:
            blocked_polls[ep] -= 1
            return True
        return False

    a = Enactor("A", s, EPS, is_blocked=is_blocked).run()
    next(a)  # read gen 1
    next(a)  # check
    next(a)  # write ep-1
    next(a)  # ep-2 blocked (1st)
    p.publish(["10.0.0.2"])  # newer plan appears while A is stuck
    remaining = run_to_end(a)

    assert applied(s) == [1, 1, 1]  # A still writes gen 1, never re-reads
    assert remaining == 1 + 2  # 2nd blocked poll + writes to ep-2, ep-3


def test_stale_check_lets_old_generation_overwrite_newer():
    """The TOCTOU: A passes its check, B applies gen 3, A writes gen 1.

    Invariant I2 (applied generation never goes backwards) is violated.
    """
    s = InMemoryStore()
    p = Planner(s)
    p.publish(["10.0.0.1"])

    a = Enactor("A", s, EPS).run()
    next(a)  # A reads latest = 1
    next(a)  # A checks ep-1: applied 0 < 1, so A will write

    p.publish(["10.0.0.2"])
    p.publish(["10.0.0.3"])
    run_to_end(Enactor("B", s, EPS).run())
    assert applied(s) == [3, 3, 3]

    run_to_end(a)  # slow A resumes; no re-check before writing
    assert applied(s) == [1, 1, 1]  # went backwards: 3 -> 1


def test_fresh_check_rejects_older_generation():
    """Contrast: if B lands BEFORE A's check, the check catches it."""
    s = InMemoryStore()
    p = Planner(s)
    p.publish(["10.0.0.1"])

    a = Enactor("A", s, EPS).run()
    next(a)  # A reads latest = 1, has not checked yet

    p.publish(["10.0.0.2"])
    p.publish(["10.0.0.3"])
    run_to_end(Enactor("B", s, EPS).run())

    run_to_end(a)  # A's check sees 3 >= 1 and stops
    assert applied(s) == [3, 3, 3]


def test_roll_forward_reads_current_plan_first():
    s = InMemoryStore()
    p = Planner(s)
    p.publish(["10.0.0.1"])
    run_to_end(Enactor("A", s, EPS).run())
    p.publish(["10.0.0.2"])
    steps = run_to_end(Enactor("A", s, EPS).run())
    assert applied(s) == [2, 2, 2]
    # read + check + read current plan + 3 writes
    assert steps == 6


def test_missing_current_plan_aborts_without_writing():
    s = InMemoryStore()
    p = Planner(s)
    p.publish(["10.0.0.1"])
    run_to_end(Enactor("A", s, EPS).run())
    p.publish(["10.0.0.2"])
    s.delete_plan(1)  # active plan gone
    steps = run_to_end(Enactor("A", s, EPS).run())
    assert applied(s) == [1, 1, 1]  # nothing written
    assert steps == 3  # read + check + read current plan
