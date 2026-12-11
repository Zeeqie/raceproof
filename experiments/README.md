# Experiments

All raw data in this folder is produced by `make e1` and is byte-for-byte
reproducible: running it twice gives identical files (same sha256). Every
number in the tables below is output of `scripts/summarise.py`, copied
verbatim from the `*_summary.md` files.

## E1 (reproduction rate) and E3 (time to failure), buggy mode

### Method

| Item | Value |
|---|---|
| Command | `make e1` |
| Seeds | 0-999, one simulation per seed |
| Steps per run | 600 scheduler steps (one store operation each) |
| Endpoints | 3 (`ep-1`, `ep-2`, `ep-3`); the one-time check reads `ep-1` |
| Actors | Planner, Enactors A, B, C |
| Scheduling weights | Planner 0.3, normal Enactor 1.0, slow Enactor `uniform(0.02, 0.2)` drawn per seed |
| Slow Enactor | one of A/B/C, drawn per seed |
| Blocked write | each attempt blocked with probability 0.1, retried with the same generation |
| Cleanup | every Enactor, `cleanup_keep=1` (after applying G, delete plans < G-1, age only) |
| Control | same seeds and settings, cleanup disabled (`--no-cleanup`) |
| k (I4) | 3 recovery passes |
| Checker | runs after every step (see `src/raceproof/checker.py`) |
| Python | 3.12.15 (Darwin arm64); replays are exact per Python version (D6) |

Randomness: one `random.Random(seed)` per run, consumed in a fixed order
(DECISIONS.md D6). Any run can be replayed with `make replay SEED=N`.

### Definitions

| Term | Meaning |
|---|---|
| broke | at some step, an applied endpoint resolved to no IPs (I1) or pointed at a deleted plan (I3) |
| stuck | a break was still present after k=3 complete Enactor passes (I4) |
| I2 | at some step, an endpoint's generation was lower than one seen earlier |
| step index | 0-based index of the scheduler step at which the invariant first failed |
| median | `statistics.median` |
| p90 | nearest rank: `sorted(values)[ceil(0.9 * n) - 1]` |

"broke" and "stuck" are reported separately (D7): only a break on the
checked endpoint gets stuck; a break elsewhere can be repaired by the next
normal pass.

### What the numbers mean (and don't)

- The rates measure how reliably this harness provokes the race under the
  settings above. They are **not** an estimate of how often the real system
  failed. The settings (one Enactor up to 50x slower, 10% blocked writes,
  `cleanup_keep=1`) are chosen to make the race likely.
- The control isolates cleanup: with no deletes, I1/I3/I4 cannot happen, and
  0/1000 confirms the checker does not report false breaks. The stale write
  itself (I2) still happens.
- The control uses the same seeds and settings, but it is not the same
  interleaving minus the deletes: cleanup operations consume scheduler steps
  and RNG draws, so a seed's buggy and control runs diverge after the first
  cleanup. Compare the two as distributions, not run by run.

### Results

Raw data: [e1_buggy.csv](e1_buggy.csv), [e1_control_no_cleanup.csv](e1_control_no_cleanup.csv)

### e1_buggy.csv

| Run | Value |
|---|---|
| CSV sha256 | `c7495dd762a58274dc97a85b70a2fb098013e0570c81fbd733ae418fa35bded2` |
| Seeds | 0-999 (1000 runs) |
| Steps | 600 |
| Endpoints | 3 |
| k | 3 |
| cleanup_keep | 1 |

| Outcome | Runs | Rate |
|---|---|---|
| broke (any I1 or I3) | 873/1000 | 87.3% |
| stuck (I4) | 631/1000 | 63.1% |
| I2 (generation went backwards) | 995/1000 | 99.5% |
| any invariant | 995/1000 | 99.5% |

| Time to failure (step index) | Runs | Median | p90 |
|---|---|---|---|
| first violation of any invariant (broke runs) | 873 | 92 | 250 |
| first break, min(I1, I3) (broke runs) | 873 | 191 | 432 |
| first stuck, I4 (stuck runs) | 631 | 245 | 505 |

### e1_control_no_cleanup.csv

| Run | Value |
|---|---|
| CSV sha256 | `f95c350952e2d18352937d113e810c45a15768f23185b4f0e05a48c9201eb5f5` |
| Seeds | 0-999 (1000 runs) |
| Steps | 600 |
| Endpoints | 3 |
| k | 3 |
| cleanup_keep | none (cleanup off) |

| Outcome | Runs | Rate |
|---|---|---|
| broke (any I1 or I3) | 0/1000 | 0.0% |
| stuck (I4) | 0/1000 | 0.0% |
| I2 (generation went backwards) | 1000/1000 | 100.0% |
| any invariant | 1000/1000 | 100.0% |

| Time to failure (step index) | Runs | Median | p90 |
|---|---|---|---|
| first violation of any invariant (broke runs) | 0 | n/a | n/a |
| first break, min(I1, I3) (broke runs) | 0 | n/a | n/a |
| first stuck, I4 (stuck runs) | 0 | n/a | n/a |
