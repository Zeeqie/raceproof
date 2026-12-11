"""Resolver: endpoint -> active plan -> IPs.

An empty result is an outage (invariant I1), unless the endpoint has never
had a plan applied. Telling those two cases apart is the invariant checker's
job; the resolver just reports what a client would see.
"""

from __future__ import annotations

from raceproof.store import Store


def resolve(store: Store, endpoint: str) -> tuple[str, ...]:
    generation = store.get_endpoint(endpoint).active_generation
    if generation == 0:
        return ()
    plan = store.get_plan(generation)
    if plan is None:
        # Endpoint points at a plan that no longer exists. This is the outage.
        return ()
    return plan.ips
