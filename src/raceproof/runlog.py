"""CSV layout for threaded runs, shared by E4 (DynamoDB Local) and the AWS demo.

scripts/e4_summary.py reads files in this layout.
"""

from __future__ import annotations

from raceproof.threaded import ThreadedResult

RUN_COLUMNS = (
    "config", "seed", "fixes", "slow_phase", "duration_s", "slow_enactor",
    "slow_delay_ms", "wall_s", "samples", "mean_sample_ms", "broke",
    "first_break_s", "broken_samples", "unconfirmed_samples", "i2",
    "broken_at_end", "plans_published", "passes", "rejected_writes",
    "skipped_deletes", "self_heals",
)
LATENCY_COLUMNS = ("config", "seed", "op", "outcome", "micros")


def run_row(label: str, r: ThreadedResult) -> list:
    return [
        label, r.seed, "+".join(r.fixes) or "none", r.slow_phase, r.duration_s,
        r.slow_enactor, f"{r.slow_delay_ms:.1f}", f"{r.wall_s:.3f}", r.samples,
        f"{r.mean_sample_ms:.2f}", int(r.broke),
        "" if r.first_break_s is None else f"{r.first_break_s:.3f}",
        r.broken_samples, r.unconfirmed_samples, int(r.i2), int(r.broken_at_end),
        r.plans_published, r.passes, r.rejected_writes, r.skipped_deletes, r.self_heals,
    ]


def latency_rows(label: str, r: ThreadedResult) -> list[list]:
    return [[label, r.seed, t.op, t.outcome, t.micros] for t in r.timings]


def progress(done: int, total: int, label: str, r: ThreadedResult) -> str:
    return (
        f"[{done:>3}/{total}] seed={r.seed:<3} {label:<17} broke={int(r.broke)} "
        f"end={int(r.broken_at_end)} i2={int(r.i2)} rejected={r.rejected_writes} "
        f"wall={r.wall_s:.2f}s"
    )
