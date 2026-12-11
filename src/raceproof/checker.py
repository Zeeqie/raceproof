"""Invariant checker.

Pure: reads the store, never writes it, no I/O of its own, no randomness.
Same store state + same arguments -> same list of violations, same order.

  I1  every applied endpoint resolves to >= 1 IP
      (active_generation 0 = never applied, not a violation)
  I2  an endpoint's applied generation never goes backwards
  I3  the active plan of an endpoint is never deleted
  I4  a broken endpoint (I1 or I3) recovers within k recovery passes

Note: in this model I3 always implies I1 (a missing plan resolves to no
IPs), and I4 is only raised on top of I1/I3.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from raceproof.resolver import resolve
from raceproof.store import Store


@dataclass(frozen=True)
class Violation:
    invariant: str  # "I1" .. "I4"
    endpoint: str
    detail: str


def applied_generations(store: Store, endpoints: Sequence[str]) -> dict[str, int]:
    """Snapshot of each endpoint's active generation. Append to history."""
    return {ep: store.get_endpoint(ep).active_generation for ep in endpoints}


def check(
    store: Store,
    endpoints: Sequence[str],
    history: Sequence[Mapping[str, int]],
    *,
    recovery_passes: int | Mapping[str, int] = 0,
    k: int = 3,
) -> list[Violation]:
    """Return every invariant violation in the current state.

    history          -- earlier snapshots from applied_generations(), oldest
                        first; used for I2
    recovery_passes  -- complete Enactor passes run since the endpoint became
                        (continuously) broken; a mapping gives one count per
                        endpoint (missing = 0), an int applies to all; used
                        for I4 (DECISIONS.md D10)
    k                -- passes allowed before a broken endpoint counts as
                        stuck (I4)
    """
    if k < 1:
        raise ValueError("k must be >= 1")

    violations: list[Violation] = []
    for ep in endpoints:
        gen = store.get_endpoint(ep).active_generation
        broken = False
        passes = (
            recovery_passes.get(ep, 0)
            if isinstance(recovery_passes, Mapping)
            else recovery_passes
        )

        if gen > 0 and resolve(store, ep) == ():
            broken = True
            violations.append(
                Violation("I1", ep, f"active generation {gen} resolves to no IPs")
            )

        highest_seen = max((snap.get(ep, 0) for snap in history), default=0)
        if gen < highest_seen:
            violations.append(
                Violation("I2", ep, f"generation {gen} < previously seen {highest_seen}")
            )

        if gen > 0 and store.get_plan(gen) is None:
            broken = True
            violations.append(Violation("I3", ep, f"active plan {gen} is missing"))

        if broken and passes >= k:
            violations.append(
                Violation("I4", ep, f"still broken after {passes} recovery passes")
            )

    return violations
