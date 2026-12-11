"""Hand-built interleavings shared by several tests."""

from __future__ import annotations

from collections.abc import Iterator

from raceproof.checker import applied_generations
from raceproof.enactor import Enactor
from raceproof.in_memory import InMemoryStore
from raceproof.planner import Planner

EPS = ["ep-1", "ep-2", "ep-3"]


def full_outage(
    fixes: frozenset[str] = frozenset(),
    keep_newest: int = 3,
    ops: list[str] | None = None,
) -> tuple[InMemoryStore, Planner, list[dict[str, int]]]:
    """Replay the postmortem interleaving; snapshot after every step.

    Same sequence as test_full_outage_stale_write_plus_cleanup. Returns the
    store, the planner and the snapshot history (for I2). `fixes` and
    `keep_newest` are passed to both Enactors; the default is buggy mode.
    If `ops` is given, every op label is appended to it as "<actor>: <op>".
    """
    s = InMemoryStore()
    p = Planner(s)
    history: list[dict[str, int]] = []

    def record(actor: str, op: str) -> None:
        history.append(applied_generations(s, EPS))
        if ops is not None:
            ops.append(f"{actor}: {op}")

    def step(actor: str, g: Iterator[str]) -> None:
        record(actor, next(g))

    def finish(actor: str, g: Iterator[str]) -> None:
        for op in g:
            record(actor, op)

    p.publish(["10.0.0.1"])
    a = Enactor("A", s, EPS, fixes=fixes, keep_newest=keep_newest).run()
    step("A", a)  # A reads latest = 1
    step("A", a)  # A checks: 0 < 1

    p.publish(["10.0.0.2"])
    p.publish(["10.0.0.3"])
    b = Enactor(
        "B", s, EPS, cleanup_keep=1, fixes=fixes, keep_newest=keep_newest
    ).run()
    for _ in range(6):
        step("B", b)  # read, check, 3 writes, list plans

    finish("A", a)  # buggy: A writes gen 1 everywhere
    finish("B", b)  # buggy: B deletes plan 1
    return s, p, history
