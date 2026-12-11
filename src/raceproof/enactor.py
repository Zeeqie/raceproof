"""Enactor: picks up the latest plan and applies it to each endpoint.

The apply loop is not implemented yet (see TODOs in run()).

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
        """Apply the latest plan to every endpoint, one store op per step.

        TODO (buggy mode, faithful to the postmortem):
        # yield after each store operation

          1. Read the latest plan generation from the store.
          2. ONE-TIME check, here at the start only: is it newer than what the
             first endpoint currently has applied? If not, return.
          3. For each endpoint, in order:
               - while is_blocked(endpoint): yield and retry
               - write the plan generation to the endpoint (unconditional)
               - yield
          4. Do NOT re-check the generation before step 3's write. That gap
             between the check (2) and the write (3) is the TOCTOU.

        Later, behind flags, this gains Fix A (conditional write at write time)
        and Fix C (self-heal if the active plan is missing).
        """
        raise NotImplementedError("Enactor apply loop not implemented yet")
