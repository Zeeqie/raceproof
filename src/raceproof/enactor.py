"""Enactor: picks up the latest plan and applies it to each endpoint.

With no fixes enabled this is the buggy mode, faithful to the postmortem:
  - the "is my plan newer?" check happens once, before any write, and is
    never repeated;
  - optional cleanup deletes old plans by generation number only, without
    checking which plan any endpoint currently points at;
  - rolling forward needs the currently active plan, so if that plan is
    missing the pass aborts without writing. After an outage every pass
    aborts: the system is stuck until manual repair.

Fixes (each independently switchable, see DECISIONS.md D8, D9):
  A  every endpoint write is a compare-and-set: "only if my generation is
     newer than what is there now", checked by the store AT WRITE TIME.
     A rejected write ends the pass (a newer plan already won).
  B  cleanup deletes a plan only if no endpoint points at it, checked by
     the store AT DELETE TIME, and always keeps the newest `keep_newest`
     plans.
  C  if the endpoint's current plan is missing, roll forward with the
     generation read at the start of the pass instead of aborting
     (self-heal; may need a retry, see D9).

Why a generator: the deterministic scheduler must decide who runs next after
EVERY store operation. So run() is a generator that does one store operation,
then `yield`s a short label of what it did (for the trace) and hands control
back to the scheduler. A "slow" Enactor is simply one
the scheduler doesn't advance for a while. No threads, no sleep().
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Sequence

from raceproof.store import Store

ALL_FIXES = frozenset({"A", "B", "C"})


class Enactor:
    def __init__(
        self,
        name: str,
        store: Store,
        endpoints: Sequence[str],
        is_blocked: Callable[[str], bool] = lambda endpoint: False,
        cleanup_keep: int | None = None,
        fixes: frozenset[str] = frozenset(),
        keep_newest: int = 3,
    ) -> None:
        """
        name          -- label for traces ("A", "B", "C")
        endpoints     -- endpoints this Enactor must update, in order
        is_blocked    -- injectable fault: True means a write to that endpoint
                         can't go through right now, so the Enactor must retry
        cleanup_keep  -- None: no cleanup. N: after applying generation G,
                         delete every plan with generation < G - N
        fixes         -- subset of {"A", "B", "C"}; empty = buggy mode
        keep_newest   -- Fix B only: never delete the newest N listed plans
        """
        if cleanup_keep is not None and cleanup_keep < 0:
            raise ValueError("cleanup_keep must be >= 0")
        unknown = sorted(fixes - ALL_FIXES)
        if unknown:
            raise ValueError(f"unknown fixes: {unknown}")
        if keep_newest < 1:
            raise ValueError("keep_newest must be >= 1")
        self.name = name
        self._store = store
        self._endpoints = list(endpoints)
        self._is_blocked = is_blocked
        self._cleanup_keep = cleanup_keep
        self._fixes = frozenset(fixes)
        self._keep_newest = keep_newest
        # Cost counters, summed over every pass (for E5).
        self.rejected_writes = 0  # Fix A: compare-and-set said no
        self.skipped_deletes = 0  # Fix B: plan still in use, not deleted
        self.self_heals = 0  # Fix C: missing current plan, rolled forward anyway
        # True while the current pass is a Fix C heal pass (read by the
        # simulator to attribute stale-pointer writes; no effect on behaviour).
        self.in_heal_pass = False

    def run(self) -> Iterator[str]:
        """One pass: apply the latest plan to every endpoint, then clean up.

        Yields after every store operation, so the scheduler can interleave
        other actors at each of these points.
        """
        self.in_heal_pass = False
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
        # deleted it, the state is inconsistent: buggy mode gives up, Fix C
        # rolls forward to the latest plan anyway.
        if applied != 0:
            current = self._store.get_plan(applied)
            missing = current is None
            heal = missing and "C" in self._fixes
            yield (
                f"read plan {applied}"
                + (" MISSING" if missing else "")
                + (" -> self-heal" if heal else "")
            )
            if missing and not heal:
                return  # stuck: cannot roll forward, nothing written
            if heal:
                self.self_heals += 1
                self.in_heal_pass = True

        # USE (time of use).
        # Buggy: unconditional writes, no re-check. Between the CHECK above
        # and each write below, other Enactors may have applied a newer
        # generation. This gap is the TOCTOU.
        # Fix A: each write re-checks atomically inside the store.
        for endpoint in self._endpoints:
            while self._is_blocked(endpoint):
                yield f"blocked {endpoint}"  # retry later, SAME generation
            if "A" in self._fixes:
                if not self._store.set_endpoint_if_newer(endpoint, generation):
                    self.rejected_writes += 1
                    yield f"write-if-newer {endpoint}={generation} REJECTED"
                    return  # a newer plan already won; no cleanup either
                yield f"write-if-newer {endpoint}={generation} ok"
            else:
                self._store.set_endpoint(endpoint, generation)
                yield f"write {endpoint}={generation}"

        if self._cleanup_keep is not None:
            yield from self._cleanup(generation)

    def _cleanup(self, applied_generation: int) -> Iterator[str]:
        """Delete plans older than applied_generation - cleanup_keep.

        Buggy: age is the ONLY criterion. Nothing checks whether an endpoint
        still points at a plan before deleting it, and the list read below
        can be stale by the time each delete runs. That is the I3 bug.

        Fix B: also keep the newest `keep_newest` listed plans, and delete
        only if the store confirms, at delete time, that no endpoint uses it.
        """
        assert self._cleanup_keep is not None
        threshold = applied_generation - self._cleanup_keep
        generations = self._store.list_generations()
        yield f"list plans {generations}"

        fix_b = "B" in self._fixes
        protected = generations[-self._keep_newest:] if fix_b else []
        for g in generations:
            if g >= threshold or g in protected:
                continue
            if fix_b:
                if self._store.delete_plan_if_unused(g, self._endpoints):
                    yield f"delete-if-unused plan {g} ok"
                else:
                    self.skipped_deletes += 1
                    yield f"delete-if-unused plan {g} SKIPPED (in use)"
            else:
                self._store.delete_plan(g)  # unconditional delete
                yield f"delete plan {g}"
