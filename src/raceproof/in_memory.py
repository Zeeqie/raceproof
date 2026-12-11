"""In-memory Store backend: plain dicts, no I/O, no threads.

Because nothing here blocks or sleeps, the simulator can decide exactly
when each operation runs. That is what makes a run replayable from a seed.
"""

from __future__ import annotations

from collections.abc import Sequence

from raceproof.store import EndpointState, Plan, Store


class InMemoryStore(Store):
    def __init__(self) -> None:
        self._plans: dict[int, Plan] = {}
        self._endpoints: dict[str, int] = {}

    # --- plans table ---
    def put_plan(self, plan: Plan) -> None:
        self._plans[plan.generation] = plan

    def get_plan(self, generation: int) -> Plan | None:
        return self._plans.get(generation)

    def latest_generation(self) -> int:
        return max(self._plans, default=0)

    def list_generations(self) -> list[int]:
        return sorted(self._plans)

    def delete_plan(self, generation: int) -> None:
        # Idempotent: deleting a missing plan is a no-op, like DynamoDB DeleteItem.
        self._plans.pop(generation, None)

    def delete_plan_if_unused(self, generation: int, endpoints: Sequence[str]) -> bool:
        # One call, no yield inside: atomic from the simulator's point of view.
        if any(self._endpoints.get(ep, 0) == generation for ep in endpoints):
            return False
        self._plans.pop(generation, None)
        return True

    # --- endpoints table ---
    def get_endpoint(self, endpoint: str) -> EndpointState:
        return EndpointState(active_generation=self._endpoints.get(endpoint, 0))

    def set_endpoint(self, endpoint: str, generation: int) -> None:
        self._endpoints[endpoint] = generation

    def set_endpoint_if_newer(self, endpoint: str, generation: int) -> bool:
        # One call, no yield inside: atomic from the simulator's point of view.
        if self._endpoints.get(endpoint, 0) < generation:
            self._endpoints[endpoint] = generation
            return True
        return False
