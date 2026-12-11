"""Deterministic simulator: one seed -> one exact interleaving.

A single random.Random(seed) makes every choice in a run:
  - which Enactor is slow, and how slow;
  - which actor (Planner, A, B, C) advances at each step;
  - whether an endpoint write is blocked when an Enactor tries it.
Nothing reads the clock, the global `random` module, or set/hash ordering,
so the same seed always replays the same run, step for step.

Usage:
  python -m raceproof.sim --seed 7
  python -m raceproof.sim --seeds 1000 --out experiments/e1.csv
  python -m raceproof.sim --seeds 1000 --no-cleanup --out control.csv
  python -m raceproof.sim --seed 8 --fixes A,B,C
"""

from __future__ import annotations

import argparse
import csv
import random
import sys
from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from raceproof.checker import applied_generations, check
from raceproof.enactor import ALL_FIXES, Enactor
from raceproof.in_memory import InMemoryStore
from raceproof.planner import Planner
from raceproof.store import Store

ENACTORS = ("A", "B", "C")
INVARIANTS = ("I1", "I2", "I3", "I4")
KNOWN_FIXES = ALL_FIXES

PLANNER_WEIGHT = 0.3
NORMAL_WEIGHT = 1.0
SLOW_WEIGHT_RANGE = (0.02, 0.2)
BLOCK_PROBABILITY = 0.1
CLEANUP_KEEP = 1
FIX_B_KEEP_NEWEST = 3

DEFAULT_STEPS = 600


@dataclass(frozen=True)
class TraceEntry:
    step: int
    actor: str
    op: str


@dataclass(frozen=True)
class SimResult:
    seed: int
    steps: int
    endpoints: int
    k: int
    cleanup_keep: int | None
    fixes: tuple[str, ...]  # sorted, () = buggy mode
    keep_newest: int  # Fix B only
    slow_enactor: str
    slow_weight: float
    first_violation_step: int | None
    first_step_by_invariant: tuple[tuple[str, int], ...]  # in I1..I4 order
    violated: tuple[str, ...]
    rejected_writes: int  # Fix A, summed over Enactors
    skipped_deletes: int  # Fix B, summed over Enactors
    self_heals: int  # Fix C, summed over Enactors
    stale_pointer_writes: int  # writes that left an endpoint on a deleted plan
    heal_stale_writes: int  # ...of which made during a Fix C heal pass
    broken_at_end: bool  # some endpoint broken (I1/I3) after the last step
    trace: tuple[TraceEntry, ...]

    @property
    def broke(self) -> bool:
        """Some endpoint resolved to no IPs at some step (I1 or I3)."""
        return "I1" in self.violated or "I3" in self.violated

    @property
    def stuck(self) -> bool:
        """A break outlived k recovery passes (I4)."""
        return "I4" in self.violated


def _planner_actor(planner: Planner) -> Iterator[str]:
    n = 0
    while True:
        n += 1
        plan = planner.publish([f"10.0.{n // 256}.{n % 256}"])
        yield f"publish gen {plan.generation}"


class _EnactorActor:
    """Runs an Enactor's passes back to back, forever."""

    def __init__(self, enactor: Enactor) -> None:
        self.enactor = enactor
        self._pass: Iterator[str] | None = None

    def step(self) -> tuple[str, bool]:
        """Advance one op. Returns (op label, whether a pass just completed).

        A pass is only seen to be complete when its generator is exhausted,
        which is detected on this actor's next turn; that turn then starts
        the next pass and performs its first op.
        """
        completed = False
        if self._pass is not None:
            op = next(self._pass, None)
            if op is not None:
                return op, False
            completed = True
        self._pass = self.enactor.run()
        return next(self._pass), completed  # a pass always yields at least once


def _left_pointer_to_deleted_plan(store: Store, op: str) -> bool:
    """Observer only (no store writes, no RNG): did this step's endpoint
    write leave the endpoint pointing at a plan that no longer exists?

    Matches successful writes: "write ep-2=6" and "write-if-newer ep-2=6 ok".
    """
    parts = op.split()
    if not parts or parts[0] not in ("write", "write-if-newer"):
        return False
    if parts[0] == "write-if-newer" and parts[-1] != "ok":
        return False
    endpoint = parts[1].split("=")[0]
    gen = store.get_endpoint(endpoint).active_generation
    return store.get_plan(gen) is None


def simulate(
    seed: int,
    *,
    steps: int = DEFAULT_STEPS,
    endpoints: int = 3,
    k: int = 3,
    cleanup_keep: int | None = CLEANUP_KEEP,
    fixes: frozenset[str] = frozenset(),
    keep_newest: int = FIX_B_KEEP_NEWEST,
) -> SimResult:
    """Run one seeded simulation.

    cleanup_keep=None disables cleanup for every Enactor (negative control:
    no plan is ever deleted, so I1/I3 must never fire).
    fixes: subset of {"A", "B", "C"} applied to every Enactor; empty = buggy.
    keep_newest: Fix B's "never delete the newest N plans"; ignored without B.
    """
    if steps < 1 or endpoints < 1:
        raise ValueError("steps and endpoints must be >= 1")
    unknown = sorted(fixes - KNOWN_FIXES)
    if unknown:
        raise ValueError(f"unknown fixes: {unknown}")

    rng = random.Random(seed)
    eps = [f"ep-{i}" for i in range(1, endpoints + 1)]
    store: Store = InMemoryStore()

    slow = rng.choice(ENACTORS)
    slow_weight = rng.uniform(*SLOW_WEIGHT_RANGE)

    def is_blocked(endpoint: str) -> bool:
        return rng.random() < BLOCK_PROBABILITY

    names = ["planner", *ENACTORS]
    weights = [PLANNER_WEIGHT] + [
        slow_weight if n == slow else NORMAL_WEIGHT for n in ENACTORS
    ]
    planner = _planner_actor(Planner(store))
    actors = {
        n: _EnactorActor(
            Enactor(
                n, store, eps,
                is_blocked=is_blocked,
                cleanup_keep=cleanup_keep,
                fixes=fixes,
                keep_newest=keep_newest,
            )
        )
        for n in ENACTORS
    }

    # I2 history kept as a running high-water mark: same answer as the full
    # snapshot list, without O(steps) work per check.
    high_water = {ep: 0 for ep in eps}
    # Per endpoint (D10): is it broken (I1/I3) right now, and how many
    # complete Enactor passes have finished since it became broken.
    broken = {ep: False for ep in eps}
    recovery_passes = {ep: 0 for ep in eps}
    first: dict[str, int] = {}
    trace: list[TraceEntry] = []
    stale_pointer_writes = 0
    heal_stale_writes = 0

    for i in range(steps):
        name = rng.choices(names, weights)[0]
        if name == "planner":
            op = next(planner)
        else:
            op, completed = actors[name].step()
            if completed:
                for ep in eps:
                    if broken[ep]:
                        recovery_passes[ep] += 1
        trace.append(TraceEntry(i, name, op))
        if _left_pointer_to_deleted_plan(store, op):
            stale_pointer_writes += 1
            if name != "planner" and actors[name].enactor.in_heal_pass:
                heal_stale_writes += 1

        violations = check(store, eps, [high_water], recovery_passes=recovery_passes, k=k)
        for v in violations:
            first.setdefault(v.invariant, i)
        now_broken = {v.endpoint for v in violations if v.invariant in ("I1", "I3")}
        for ep in eps:
            broken[ep] = ep in now_broken
            if not broken[ep]:
                recovery_passes[ep] = 0  # healed: next break starts from 0

        for ep, g in applied_generations(store, eps).items():
            high_water[ep] = max(high_water[ep], g)

    by_inv = tuple((inv, first[inv]) for inv in INVARIANTS if inv in first)
    enactors = [a.enactor for a in actors.values()]
    return SimResult(
        seed=seed,
        steps=steps,
        endpoints=endpoints,
        k=k,
        cleanup_keep=cleanup_keep,
        fixes=tuple(sorted(fixes)),
        keep_newest=keep_newest,
        slow_enactor=slow,
        slow_weight=slow_weight,
        first_violation_step=min(first.values()) if first else None,
        first_step_by_invariant=by_inv,
        violated=tuple(inv for inv, _ in by_inv),
        rejected_writes=sum(e.rejected_writes for e in enactors),
        skipped_deletes=sum(e.skipped_deletes for e in enactors),
        self_heals=sum(e.self_heals for e in enactors),
        stale_pointer_writes=stale_pointer_writes,
        heal_stale_writes=heal_stale_writes,
        broken_at_end=any(broken.values()),
        trace=tuple(trace),
    )


# --- CLI ---

CSV_FIELDS = [
    "seed", "steps", "endpoints", "k", "cleanup_keep", "fixes", "keep_newest",
    "slow_enactor",
    "slow_weight", "first_violation_step", "violated", "broke", "stuck",
    "first_I1", "first_I2", "first_I3", "first_I4",
    "rejected_writes", "skipped_deletes", "self_heals", "stale_pointer_writes",
    "heal_stale_writes", "broken_at_end",
]


def _csv_row(r: SimResult) -> dict[str, str]:
    firsts = dict(r.first_step_by_invariant)
    row = {
        "seed": str(r.seed),
        "steps": str(r.steps),
        "endpoints": str(r.endpoints),
        "k": str(r.k),
        "cleanup_keep": "" if r.cleanup_keep is None else str(r.cleanup_keep),
        "fixes": "+".join(r.fixes),
        "keep_newest": str(r.keep_newest),
        "slow_enactor": r.slow_enactor,
        "slow_weight": f"{r.slow_weight:.6f}",
        "first_violation_step": "" if r.first_violation_step is None else str(r.first_violation_step),
        "violated": "|".join(r.violated),
        "broke": str(int(r.broke)),
        "stuck": str(int(r.stuck)),
    }
    for inv in INVARIANTS:
        row[f"first_{inv}"] = str(firsts[inv]) if inv in firsts else ""
    row["rejected_writes"] = str(r.rejected_writes)
    row["skipped_deletes"] = str(r.skipped_deletes)
    row["self_heals"] = str(r.self_heals)
    row["stale_pointer_writes"] = str(r.stale_pointer_writes)
    row["heal_stale_writes"] = str(r.heal_stale_writes)
    row["broken_at_end"] = str(int(r.broken_at_end))
    return row


def write_csv(results: Sequence[SimResult], path: str) -> None:
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CSV_FIELDS, lineterminator="\n")
        w.writeheader()
        for r in results:
            w.writerow(_csv_row(r))


def _print_result(r: SimResult, tail: int) -> None:
    cleanup = "off" if r.cleanup_keep is None else f"keep={r.cleanup_keep}"
    print(f"seed={r.seed} steps={r.steps} slow={r.slow_enactor} "
          f"slow_weight={r.slow_weight:.3f} cleanup={cleanup} "
          f"fixes={'+'.join(r.fixes) or 'none'}")
    print(f"broke={int(r.broke)} stuck={int(r.stuck)} "
          f"rejected_writes={r.rejected_writes} skipped_deletes={r.skipped_deletes} "
          f"self_heals={r.self_heals} stale_pointer_writes={r.stale_pointer_writes} "
          f"heal_stale_writes={r.heal_stale_writes} broken_at_end={int(r.broken_at_end)}")
    if r.first_violation_step is None:
        print("no invariant violated")
    else:
        firsts = " ".join(f"{inv}@{s}" for inv, s in r.first_step_by_invariant)
        print(f"first violation at step {r.first_violation_step}: {firsts}")
    if tail > 0:
        print(f"--- last {min(tail, len(r.trace))} steps ---")
        for e in r.trace[-tail:]:
            print(f"{e.step:>5}  {e.actor:<7}  {e.op}")


def parse_fixes(text: str) -> frozenset[str]:
    """'A,B' -> {'A', 'B'}; '' or 'none' -> empty (buggy mode)."""
    if text.strip().lower() in ("", "none"):
        return frozenset()
    fixes = frozenset(f.strip().upper() for f in text.split(",") if f.strip())
    unknown = sorted(fixes - KNOWN_FIXES)
    if unknown:
        raise argparse.ArgumentTypeError(f"unknown fixes: {unknown}")
    return fixes


def main(argv: Sequence[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m raceproof.sim")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--seed", type=int, help="run one seed and print its trace")
    g.add_argument("--seeds", type=int, help="run seeds 0..N-1, write CSV to --out")
    p.add_argument("--out", help="CSV path (with --seeds)")
    p.add_argument("--steps", type=int, default=DEFAULT_STEPS)
    p.add_argument("--endpoints", type=int, default=3)
    p.add_argument("--k", type=int, default=3)
    p.add_argument("--no-cleanup", action="store_true",
                   help="disable cleanup for every Enactor (negative control)")
    p.add_argument("--fixes", type=parse_fixes, default=frozenset(),
                   help="comma-separated subset of A,B,C (default: none = buggy)")
    p.add_argument("--keep-newest", type=int, default=FIX_B_KEEP_NEWEST,
                   help="Fix B: never delete the newest N plans (default %(default)s)")
    p.add_argument("--tail", type=int, default=20, help="trace lines to print")
    args = p.parse_args(argv)

    kw = dict(
        steps=args.steps,
        endpoints=args.endpoints,
        k=args.k,
        cleanup_keep=None if args.no_cleanup else CLEANUP_KEEP,
        fixes=args.fixes,
        keep_newest=args.keep_newest,
    )
    if args.seed is not None:
        _print_result(simulate(args.seed, **kw), args.tail)
        return 0

    if not args.out:
        p.error("--seeds requires --out")
    results = [simulate(s, **kw) for s in range(args.seeds)]
    write_csv(results, args.out)
    print(f"wrote {len(results)} rows to {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
