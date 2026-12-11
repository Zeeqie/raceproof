"""Hand-built interleavings shared by several tests."""

from __future__ import annotations

from collections.abc import Iterator

from raceproof.checker import applied_generations
from raceproof.enactor import Enactor
from raceproof.in_memory import InMemoryStore
from raceproof.planner import Planner

EPS = ["ep-1", "ep-2", "ep-3"]


def full_outage() -> tuple[InMemoryStore, Planner, list[dict[str, int]]]:
    """Replay the postmortem interleaving; snapshot after every step.

    Same sequence as test_full_outage_stale_write_plus_cleanup. Returns the
    store, the planner and the snapshot history (for I2).
    """
    s = InMemoryStore()
    p = Planner(s)
    history: list[dict[str, int]] = []

    def step(g: Iterator[None]) -> None:
        next(g)
        history.append(applied_generations(s, EPS))

    def finish(g: Iterator[None]) -> None:
        for _ in g:
            history.append(applied_generations(s, EPS))

    p.publish(["10.0.0.1"])
    a = Enactor("A", s, EPS).run()
    step(a)  # A reads latest = 1
    step(a)  # A checks: 0 < 1

    p.publish(["10.0.0.2"])
    p.publish(["10.0.0.3"])
    b = Enactor("B", s, EPS, cleanup_keep=1).run()
    for _ in range(6):
        step(b)  # read, check, 3 writes, list plans

    finish(a)  # A writes gen 1 everywhere
    finish(b)  # B deletes plan 1
    return s, p, history
