# Experiments

All raw data in this folder is produced by `make` targets and is
byte-for-byte reproducible: running a target twice gives identical files
(same sha256). Every number in the tables below is script output, copied
verbatim from the generated `*_summary.md`, `e1_regeneration_check.txt` and
`e2/ablation.md` files.

## Known issue: the "stuck" (I4) count over-counts

The simulator counts recovery passes from the moment **any** endpoint
breaks and resets only when **every** endpoint is healthy again. Different
short breaks that overlap in time are therefore counted as one long break,
and can reach k=3 passes and be reported as "stuck" even though no single
endpoint stayed broken that long. A trace of seed 0 with Fix C shows this.
Every "stuck" column below (E1 and E2) is affected and should be read as
an upper bound until the counter is made per endpoint. "broke" and I2 are
not affected.

## E1 (reproduction rate) and E3 (time to failure), buggy mode

### Method

| Item | Value |
|---|---|
| Command | `make e1` (then `make e1-check`, see below) |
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
| stuck | a break was still present after k=3 complete Enactor passes (I4); see the known issue above |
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
| CSV sha256 | `480cc9ee2f93ced2ae4ff94b0beda031ca913c0c4299928c1a6dc3d228b8b9af` |
| Seeds | 0-999 (1000 runs) |
| Steps | 600 |
| Endpoints | 3 |
| k | 3 |
| cleanup_keep | 1 |
| Fixes | none (buggy) |
| keep_newest (Fix B only) | 3 |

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
| CSV sha256 | `875d90713305c2e3825458deb8b53edbfebada8ca4d2c864647b6418a99c55fd` |
| Seeds | 0-999 (1000 runs) |
| Steps | 600 |
| Endpoints | 3 |
| k | 3 |
| cleanup_keep | none (cleanup off) |
| Fixes | none (buggy) |
| keep_newest (Fix B only) | 3 |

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
### Regeneration check

The CSVs gained columns after the first E1 run (commit `5f743db`), so they
were regenerated. `make e1-check` compares every seed of the regenerated
files with the committed originals (read with `git show`) and fails on any
mismatch. Output ([e1_regeneration_check.txt](e1_regeneration_check.txt)):

```
experiments/e1_buggy.csv: committed@5f743db rows=1000, regenerated rows=1000
key columns compared: broke, stuck, first_I1, first_I2, first_I3, first_I4
key-column mismatches: 0
other shared columns compared: 9; mismatches: 0
columns added since 5f743db: fixes, keep_newest, rejected_writes, skipped_deletes, self_heals, stale_pointer_writes

experiments/e1_control_no_cleanup.csv: committed@5f743db rows=1000, regenerated rows=1000
key columns compared: broke, stuck, first_I1, first_I2, first_I3, first_I4
key-column mismatches: 0
other shared columns compared: 9; mismatches: 0
columns added since 5f743db: fixes, keep_newest, rejected_writes, skipped_deletes, self_heals, stale_pointer_writes
```

## E2 (ablation): which fix prevents what

### Method

| Item | Value |
|---|---|
| Command | `make e2` |
| Seeds and settings | identical to E1 (seeds 0-999, 600 steps, 3 endpoints, k=3, `cleanup_keep=1`, same weights and block probability); nothing tuned |
| Configurations | no fix, A, B, C, A+B, A+C, B+C, A+B+C, applied to all three Enactors |
| Fix B's keep-newest | 3 by default; one extra run with `keep_newest=1` isolates the conditional delete from keep-newest |
| Table | `scripts/ablation.py experiments/e2/fixes_*.csv` |

Fixes (DECISIONS.md D8, D9): A = compare-and-set endpoint write checked at
write time; B = delete a plan only if no endpoint points at it, and keep the
newest N plans; C = self-heal by rolling forward when the current plan is
missing.

### Extra columns

| Column | Meaning |
|---|---|
| rejected writes | Fix A compare-and-set rejections, summed over the 1000 runs |
| skipped deletes | Fix B deletes refused because the plan was in use, summed |
| heal attempts | Fix C self-heal passes, summed; includes heals triggered by a stale read (D9) |
| stale-pointer writes | endpoint writes that left the endpoint pointing at an already-deleted plan ("write after delete"), observed by the simulator, summed |

### Results

Raw data: [e2/](e2/)

### E2 ablation

Seeds 0-999 (1000 runs per config), steps 600, endpoints 3, k 3, cleanup_keep 1.

| Config | broke | stuck | I2 | rejected writes | skipped deletes | heal attempts | stale-pointer writes |
|---|---|---|---|---|---|---|---|
| none (buggy) | 873/1000 | 631/1000 | 995/1000 | 0 | 0 | 0 | 1815 |
| A | 0/1000 | 0/1000 | 0/1000 | 14018 | 0 | 0 | 0 |
| B | 643/1000 | 362/1000 | 993/1000 | 0 | 1102 | 0 | 1916 |
| B (keep_newest=1) | 635/1000 | 349/1000 | 995/1000 | 0 | 1295 | 0 | 1927 |
| C | 932/1000 | 411/1000 | 997/1000 | 0 | 0 | 2468 | 4036 |
| A+B | 0/1000 | 0/1000 | 0/1000 | 13677 | 0 | 0 | 0 |
| A+C | 0/1000 | 0/1000 | 0/1000 | 14763 | 0 | 825 | 0 |
| B+C | 791/1000 | 288/1000 | 996/1000 | 0 | 1347 | 1560 | 3517 |
| A+B+C | 0/1000 | 0/1000 | 0/1000 | 14340 | 0 | 721 | 0 |

| CSV | sha256 |
|---|---|
| fixes_none.csv | `480cc9ee2f93ced2ae4ff94b0beda031ca913c0c4299928c1a6dc3d228b8b9af` |
| fixes_A.csv | `c9d55515ff97c4d260aea8bce25c8eed94e5371f52c0279c8dfce8d35e93a01c` |
| fixes_B.csv | `83ffca517abb07708dc019cf7c8f7a4057c17b2e863fff8ae2cb2d8bcca31688` |
| fixes_B_keep_newest_1.csv | `69dd08bb2241fdf6625e45490dd7412c6c773616040f93e3005788d5509bc0eb` |
| fixes_C.csv | `69ad2f032ee9c68505fb5acc6cfed05dfc9f6950970cc954cb1e10107b5a11ae` |
| fixes_A_B.csv | `e637bd3b43fd7f64cdaa6733f397ba2585369380a976fd4fe4f37b7de6a9201c` |
| fixes_A_C.csv | `f039c90ad5f4bc61b26a42bc567d110ff18c6f38b848e1bd92a3841436204e1a` |
| fixes_B_C.csv | `72cbf0e296b870e3c8c9d9f9f006d336c259087bb9d5924b9958020e4b9af1b6` |
| fixes_A_B_C.csv | `12816cf7636cfac9eb665bcf16230cebdee6c27345b1a311e0c02711599a083b` |
### Interpretation (from the table only)

- **Fix A alone prevents every invariant violation in all 1000 runs**, with
  zero stale-pointer writes. In this model, A alone is sufficient. This
  supports finding 2 and does not contradict D8.
- **Fix B adds nothing measurable once A is on.** A and A+B have the same
  outcome (0 broke, 0 stuck, 0 I2), and B's conditional delete was refused
  0 times under A+B: with A on, it never found an active plan to protect.
  In this model B is defence in depth, not a needed part of the fix.
- **Fix B alone is not a fix.** It lowers broke and stuck compared with no
  fix but leaves most runs broken. Under B every delete is conditional, so
  its breaks can only come from writes that point at an already-deleted
  plan; the stale-pointer writes column shows they happen at about the same
  volume as with no fix. This matches D8's "B alone is not enough".
- **keep_newest makes no clear difference:** B with `keep_newest=1` and
  with the default 3 give close counts. The runs are not paired (they
  diverge once cleanup behaves differently), so only the distributions
  can be compared.
- **Fix C alone does not reduce how many runs break: it breaks more runs
  than no fix.** This is flagged, not explained: the table does not show
  why. C also has the most stale-pointer writes of any configuration, which
  is consistent with D9's warning that a heal can write a generation whose
  plan was already deleted, but the table does not attribute those writes
  to heals.
- **The stuck counts for C and B+C cannot be used as evidence that C fails
  to recover** (see the known issue above). Whether C bounds the length of
  an outage needs the per-endpoint I4 counter.
- **Heal attempts with A on (A+C, A+B+C) all come from stale reads:** those
  configurations never broke, so no endpoint ever pointed at a missing plan
  at a step boundary, yet heals were attempted (D9, second paragraph).
- **Not measured yet:** how often a C heal itself leaves the endpoint on a
  missing plan and needs a retry (D9). The stale-pointer column includes
  those writes but does not separate them.
