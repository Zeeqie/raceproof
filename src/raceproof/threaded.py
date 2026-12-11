"""Threaded runner: the same Planner and Enactors on real threads, real Store.

Used for E4 (does the race happen on a real backend?) and E5 (what does a
conditional write cost?). Unlike sim.py this is NOT reproducible:

  - the seed fixes which Enactor is slow, how slow, every delay each thread
    sleeps and every blocked-write draw (one Random per thread, derived from
    the seed);
  - the OS scheduler and the backend's response times decide how the
    threads interleave, and they are not seeded. The same seed gives a
    different interleaving, and possibly a different outcome, on every run.

Threads (all stop when `duration_s` has passed):
  planner      publishes a plan, sleeps, repeats
  enactor A/B/C  runs Enactor passes back to back; sleeps after every store
                 operation (`for op in enactor.run(): sleep(delay)`). One
                 Enactor is slow: its delay per op is much larger, either
                 on every op or only from its one-time check onwards
                 (`slow_phase`, DECISIONS.md D12).
  monitor      samples the invariants every few ms (see `_Monitor`)

Detection is by sampling, so a break shorter than the gap between samples
can be missed: "broke" is a lower bound. A final check runs after every
thread has joined, with nothing else writing, so `broken_at_end` is exact.
I4 (recovery within k passes) is not measured here; `broken_at_end` is the
closest measure.
"""

from __future__ import annotations

import random
import threading
import time
from collections.abc import Sequence
from dataclasses import dataclass, field

from raceproof.checker import applied_generations, check
from raceproof.enactor import ALL_FIXES, Enactor
from raceproof.planner import Planner
from raceproof.store import EndpointState, Plan, Store

ENACTORS = ("A", "B", "C")
SLOW_PHASES = ("all", "after-check")
TIMED_OPS = ("set_endpoint", "set_endpoint_if_newer", "delete_plan", "delete_plan_if_unused")


@dataclass(frozen=True)
class ThreadedConfig:
    duration_s: float = 3.0
    endpoints: int = 3
    fixes: frozenset[str] = frozenset()
    cleanup_keep: int = 1  # same as the simulator (sim.CLEANUP_KEEP)
    keep_newest: int = 3  # Fix B only (sim.FIX_B_KEEP_NEWEST)
    planner_interval_ms: tuple[float, float] = (10.0, 30.0)  # uniform per publish
    normal_delay_ms: tuple[float, float] = (1.0, 5.0)  # uniform per op
    slow_delay_ms: tuple[float, float] = (50.0, 150.0)  # slow Enactor's base, per run
    slow_jitter: tuple[float, float] = (0.5, 1.5)  # slow op delay = base * uniform(jitter)
    # Where the slow Enactor is slow (DECISIONS.md D12):
    #   "all"          after every store operation
    #   "after-check"  normal delay up to its one-time check, slow from the
    #                  check to the end of the pass (slow while applying, as
    #                  in the postmortem)
    slow_phase: str = "all"
    block_probability: float = 0.1  # same as the simulator (sim.BLOCK_PROBABILITY)
    monitor_interval_ms: float = 2.0  # sleep between samples (a sample takes longer)


@dataclass(frozen=True)
class OpTiming:
    op: str  # one of TIMED_OPS
    outcome: str  # "done" for unconditional ops, else "ok" / "rejected" / "skipped"
    micros: int


@dataclass
class ThreadedResult:
    seed: int
    fixes: tuple[str, ...]
    duration_s: float
    slow_phase: str
    slow_enactor: str
    slow_delay_ms: float
    wall_s: float = 0.0
    samples: int = 0
    mean_sample_ms: float = 0.0  # wall time between monitor samples
    broke: bool = False  # a sampled, confirmed I1/I3 on some endpoint
    first_break_s: float | None = None  # seconds from start to the first one
    broken_samples: int = 0  # samples with a confirmed break
    unconfirmed_samples: int = 0  # check() flagged I1/I3, re-read did not confirm
    i2: bool = False  # a generation was seen to go backwards (sampled or final)
    broken_at_end: bool = False  # exact: final check after all threads joined
    plans_published: int = 0
    passes: int = 0  # complete Enactor passes, all Enactors
    rejected_writes: int = 0
    skipped_deletes: int = 0
    self_heals: int = 0
    timings: list[OpTiming] = field(default_factory=list)


class TimingStore(Store):
    """Wraps a Store and times the four write/delete operations E5 compares.

    Latency is wall time around the call as the caller sees it (request,
    response, and for a failed condition the exception botocore raises).
    """

    def __init__(self, inner: Store) -> None:
        self._inner = inner
        self._lock = threading.Lock()
        self.timings: list[OpTiming] = []

    def _record(self, op: str, outcome: str, t0: int) -> None:
        micros = (time.perf_counter_ns() - t0) // 1000
        with self._lock:
            self.timings.append(OpTiming(op, outcome, micros))

    # untimed reads and plan writes
    def put_plan(self, plan: Plan) -> None:
        self._inner.put_plan(plan)

    def get_plan(self, generation: int) -> Plan | None:
        return self._inner.get_plan(generation)

    def latest_generation(self) -> int:
        return self._inner.latest_generation()

    def list_generations(self) -> list[int]:
        return self._inner.list_generations()

    def get_endpoint(self, endpoint: str) -> EndpointState:
        return self._inner.get_endpoint(endpoint)

    # timed
    def set_endpoint(self, endpoint: str, generation: int) -> None:
        t0 = time.perf_counter_ns()
        self._inner.set_endpoint(endpoint, generation)
        self._record("set_endpoint", "done", t0)

    def set_endpoint_if_newer(self, endpoint: str, generation: int) -> bool:
        t0 = time.perf_counter_ns()
        ok = self._inner.set_endpoint_if_newer(endpoint, generation)
        self._record("set_endpoint_if_newer", "ok" if ok else "rejected", t0)
        return ok

    def delete_plan(self, generation: int) -> None:
        t0 = time.perf_counter_ns()
        self._inner.delete_plan(generation)
        self._record("delete_plan", "done", t0)

    def delete_plan_if_unused(self, generation: int, endpoints: Sequence[str]) -> bool:
        t0 = time.perf_counter_ns()
        ok = self._inner.delete_plan_if_unused(generation, endpoints)
        self._record("delete_plan_if_unused", "ok" if ok else "skipped", t0)
        return ok


def confirmed_broken(store: Store, endpoint: str) -> bool:
    """Re-read to confirm a break the monitor saw while others were writing.

    check() reads an endpoint and its plan in separate requests. Between
    them the endpoint can move to a newer plan and cleanup can then delete
    the old one, so check() reports a break that never existed. Confirm by
    reading endpoint (g), plan g, endpoint again: if g is unchanged and plan g
    was missing in between, the endpoint pointed at a deleted plan at the
    second endpoint read. Generations are never reused (Planner), so a deleted
    plan never comes back.
    """
    g = store.get_endpoint(endpoint).active_generation
    if g == 0 or store.get_plan(g) is not None:
        return False
    return store.get_endpoint(endpoint).active_generation == g


class _Monitor:
    def __init__(self, store: Store, endpoints: Sequence[str], start: float) -> None:
        self._store = store
        self._eps = list(endpoints)
        self._start = start
        self.high_water = {ep: 0 for ep in self._eps}
        self.samples = 0
        self.sample_times: list[float] = []
        self.first_break_s: float | None = None
        self.broken_samples = 0
        self.unconfirmed_samples = 0
        self.i2 = False

    def sample(self) -> None:
        now = time.monotonic()
        self.sample_times.append(now)
        self.samples += 1
        violations = check(self._store, self._eps, [self.high_water])
        if any(v.invariant == "I2" for v in violations):
            self.i2 = True  # single-item consistent reads: a lower value is real
        flagged = sorted({v.endpoint for v in violations if v.invariant in ("I1", "I3")})
        if flagged:
            if any(confirmed_broken(self._store, ep) for ep in flagged):
                self.broken_samples += 1
                if self.first_break_s is None:
                    self.first_break_s = now - self._start
            else:
                self.unconfirmed_samples += 1
        for ep, g in applied_generations(self._store, self._eps).items():
            self.high_water[ep] = max(self.high_water[ep], g)


def run_threaded(store: Store, seed: int, config: ThreadedConfig = ThreadedConfig()) -> ThreadedResult:
    """One threaded run on `store`, which must start empty (fresh tables)."""
    unknown = sorted(config.fixes - ALL_FIXES)
    if unknown:
        raise ValueError(f"unknown fixes: {unknown}")
    if config.slow_phase not in SLOW_PHASES:
        raise ValueError(f"slow_phase must be one of {SLOW_PHASES}")
    if config.duration_s <= 0 or config.endpoints < 1:
        raise ValueError("duration_s must be > 0 and endpoints >= 1")

    master = random.Random(seed)
    slow = master.choice(ENACTORS)
    slow_base_ms = master.uniform(*config.slow_delay_ms)
    eps = [f"ep-{i}" for i in range(1, config.endpoints + 1)]

    timed = TimingStore(store)
    stop = threading.Event()
    errors: list[BaseException] = []
    passes = [0]
    passes_lock = threading.Lock()
    planner = Planner(timed)
    published = [0]

    def guarded(fn):
        def wrapper():
            try:
                fn()
            except BaseException as e:  # surface thread failures to the caller
                errors.append(e)
                stop.set()
        return wrapper

    def planner_loop() -> None:
        rng = random.Random(f"{seed}:planner")
        n = 0
        while not stop.is_set():
            n += 1
            planner.publish([f"10.0.{n // 256}.{n % 256}"])
            published[0] = n
            stop.wait(rng.uniform(*config.planner_interval_ms) / 1000)

    def enactor_loop(name: str) -> None:
        rng = random.Random(f"{seed}:{name}")
        enactor = Enactor(
            name, timed, eps,
            is_blocked=lambda ep: rng.random() < config.block_probability,
            cleanup_keep=config.cleanup_keep,
            fixes=config.fixes,
            keep_newest=config.keep_newest,
        )

        def delay_s(slow_now: bool) -> float:
            if slow_now:
                return slow_base_ms * rng.uniform(*config.slow_jitter) / 1000
            return rng.uniform(*config.normal_delay_ms) / 1000

        enactors[name] = enactor
        while not stop.is_set():
            finished = True
            checked = False
            for op in enactor.run():
                checked = checked or op.startswith("check ")
                slow_now = name == slow and (config.slow_phase == "all" or checked)
                if stop.wait(delay_s(slow_now)):
                    finished = False
                    break
            if finished:
                with passes_lock:
                    passes[0] += 1

    enactors: dict[str, Enactor] = {}
    start = time.monotonic()
    monitor = _Monitor(store, eps, start)  # reads the raw store: not timed

    def monitor_loop() -> None:
        while not stop.is_set():
            monitor.sample()
            stop.wait(config.monitor_interval_ms / 1000)

    threads = [threading.Thread(target=guarded(planner_loop), name="planner")]
    threads += [
        threading.Thread(target=guarded(lambda n=n: enactor_loop(n)), name=f"enactor-{n}")
        for n in ENACTORS
    ]
    threads.append(threading.Thread(target=guarded(monitor_loop), name="monitor"))
    for t in threads:
        t.start()
    stop.wait(config.duration_s)
    stop.set()
    for t in threads:
        t.join()
    wall = time.monotonic() - start
    if errors:
        raise RuntimeError(f"seed {seed}: a thread failed") from errors[0]

    # Final check: all threads joined, nothing else writes, so this is exact.
    final = check(store, eps, [monitor.high_water])
    broken_at_end = any(v.invariant in ("I1", "I3") for v in final)
    gaps = [b - a for a, b in zip(monitor.sample_times, monitor.sample_times[1:])]
    return ThreadedResult(
        seed=seed,
        fixes=tuple(sorted(config.fixes)),
        duration_s=config.duration_s,
        slow_phase=config.slow_phase,
        slow_enactor=slow,
        slow_delay_ms=slow_base_ms,
        wall_s=wall,
        samples=monitor.samples,
        mean_sample_ms=1000 * sum(gaps) / len(gaps) if gaps else 0.0,
        # A break still present at the end counts even if no sample caught it.
        broke=monitor.first_break_s is not None or broken_at_end,
        first_break_s=monitor.first_break_s,
        broken_samples=monitor.broken_samples,
        unconfirmed_samples=monitor.unconfirmed_samples,
        i2=monitor.i2 or any(v.invariant == "I2" for v in final),
        broken_at_end=broken_at_end,
        plans_published=published[0],
        passes=passes[0],
        rejected_writes=sum(e.rejected_writes for e in enactors.values()),
        skipped_deletes=sum(e.skipped_deletes for e in enactors.values()),
        self_heals=sum(e.self_heals for e in enactors.values()),
        timings=list(timed.timings),
    )
