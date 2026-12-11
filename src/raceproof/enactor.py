"""Enactor: picks up the latest plan and applies it to each endpoint.

This is the buggy mode, faithful to the postmortem: the "is my plan newer?"
check happens once, before any write, and is never repeated.

Why a generator: the deterministic scheduler must decide who runs next after
EVERY store operation. So run() is a generator that does one store operation,
then `yield`s control back to the scheduler. A "slow" Enactor is simply one
the scheduler doesn't advance for a while. No threads, no sleep().
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Sequence

from raceproof.store import Store


class Enactor:
    def __init__(
        self,
        name: str,
        store: Store,
        endpoints: Sequence[str],
        is_blocked: Callable[[str], bool] = lambda endpoint: False,
    ) -> None:
        """
        name        -- label for traces ("A", "B", "C")
        endpoints   -- endpoints this Enactor must update, in order
        is_blocked  -- injectable fault: True means a write to that endpoint
                       can't go through right now, so the Enactor must retry
        """
        self.name = name
        self._store = store
        self._endpoints = list(endpoints)
        self._is_blocked = is_blocked

    def run(self) -> Iterator[None]:
        """One pass: apply the latest plan to every endpoint.

        Yields after every store operation, so the scheduler can interleave
        other actors at each of these points.
        """
        if not self._endpoints:
            return

        # Read: which plan should I apply?
        generation = self._store.latest_generation()
        yield
        if generation == 0:
            return  # no plan published yet

        # CHECK (time of check): one-time, against the first endpoint only.
        applied = self._store.get_endpoint(self._endpoints[0]).active_generation
        yield
        if generation <= applied:
            return  # already up to date

        # USE (time of use): unconditional writes, no re-check.
        # Between the CHECK above and each write below, other Enactors may
        # have applied a newer generation. This gap is the TOCTOU.
        for endpoint in self._endpoints:
            while self._is_blocked(endpoint):
                yield  # retry later with the SAME generation
            self._store.set_endpoint(endpoint, generation)
            yield
