"""Planner: periodically publishes a new plan generation.

It only ever writes to the plans table. Applying a plan to endpoints is the
Enactors' job.
"""

from __future__ import annotations

from collections.abc import Sequence

from raceproof.store import Plan, Store


class Planner:
    def __init__(self, store: Store) -> None:
        self._store = store
        # Own counter, not store.latest_generation() on every call: if cleanup
        # ever deleted the newest plan, re-reading the store would reuse a
        # generation number. Generations must only go up.
        self._next_generation = store.latest_generation() + 1

    def publish(self, ips: Sequence[str]) -> Plan:
        """Write the next generation and return it."""
        plan = Plan(generation=self._next_generation, ips=tuple(ips))
        self._store.put_plan(plan)
        self._next_generation += 1
        return plan
