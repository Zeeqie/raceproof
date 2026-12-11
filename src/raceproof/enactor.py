"""Enactor: picks up the latest plan and applies it to each endpoint.

This is the buggy mode, faithful to the postmortem:
  - the "is my plan newer?" check happens once, before any write, and is
    never repeated;
  - optional cleanup deletes old plans by generation number only, without
    checking which plan any endpoint currently points at;
  - rolling forward needs the currently active plan, so if that plan is
    missing the pass aborts without writing. After an outage every pass
    aborts: the system is stuck until manual repair.

Why a generator: the deterministic scheduler must decide who runs next after
EVERY store operation. So run() is a generator that does one store operation,
then `yield`s a short label of what it did (for the trace) and hands control
back to the scheduler. A "slow" Enactor is simply one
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
        cleanup_keep: int | None = None,
    ) -> None:
        """
        name          -- label for traces ("A", "B", "C")
        endpoints     -- endpoints this Enactor must update, in order
        is_blocked    -- injectable fault: True means a write to that endpoint
                         can't go through right now, so the Enactor must retry
        cleanup_keep  -- None: no cleanup. N: after applying generation G,
                         delete every plan with generation < G - N
        """
        if cleanup_keep is not None and cleanup_keep < 0:
            raise ValueError("cleanup_keep must be >= 0")
        self.name = name
        self._store = store
        self._endpoints = list(endpoints)
        self._is_blocked = is_blocked
        self._cleanup_keep = cleanup_keep

    def run(self) -> Iterator[str]:
        """One pass: apply the latest plan to every endpoint, then clean up.

        Yields after every store operation, so the scheduler can interleave
        other actors at each of these points.
        """
        if not self._endpoints:
            return

        # Read: which plan should I apply?
        generation = self._store.latest_generation()
        yield f"read latest={generation}"
        if generation == 0:
            return  # no plan published yet

        # CHECK (time of check): one-time, against the first endpoint only.
        applied = self._store.get_endpoint(self._endpoints[0]).active_generation
        yield f"check {self._endpoints[0]}={applied} vs {generation}"
        if generation <= applied:
            return  # already up to date

        # Rolling forward starts from the currently active plan. If cleanup
        # deleted it, the state is inconsistent and this pass gives up.
        if applied != 0:
            current = self._store.get_plan(applied)
            yield f"read plan {applied}" + (" MISSING" if current is None else "")
            if current is None:
                return  # stuck: cannot roll forward, nothing written

        # USE (time of use): unconditional writes, no re-check.
        # Between the CHECK above and each write below, other Enactors may
        # have applied a newer generation. This gap is the TOCTOU.
        for endpoint in self._endpoints:
            while self._is_blocked(endpoint):
                yield f"blocked {endpoint}"  # retry later, SAME generation
            self._store.set_endpoint(endpoint, generation)
            yield f"write {endpoint}={generation}"

        if self._cleanup_keep is not None:
            yield from self._cleanup(generation)

    def _cleanup(self, applied_generation: int) -> Iterator[str]:
        """Delete plans older than applied_generation - cleanup_keep.

        Age is the ONLY criterion. Nothing checks whether an endpoint still
        points at a plan before deleting it, and the list read below can be
        stale by the time each delete runs. That is the I3 bug.
        """
        assert self._cleanup_keep is not None
        threshold = applied_generation - self._cleanup_keep
        generations = self._store.list_generations()
        yield f"list plans {generations}"
        for g in generations:
            if g < threshold:
                self._store.delete_plan(g)  # unconditional delete
                yield f"delete plan {g}"
