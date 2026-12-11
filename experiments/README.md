# Experiments

All raw data in this folder is produced by `make` targets and is
byte-for-byte reproducible: running a target twice gives identical files
(same sha256). Every number in the tables below is script output, copied
verbatim from the generated `*_summary.md`, `regeneration_check.md` and
`e2/ablation.md` files.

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
| stuck | one endpoint stayed broken while k=3 complete Enactor passes finished (I4, counted per endpoint, DECISIONS.md D10); means "not recovered within 3 passes", not "never recovers" |
| broken at end | some endpoint was broken (I1 or I3) after the last step: the closer measure of "needs manual repair" |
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
| CSV sha256 | `6a215a59ca55bb88fdc7ebe398ba7f31e239cdfd8f938ac0db8495b19e38504a` |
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
| broken at end (I1 or I3 after the last step) | 541/1000 | 54.1% |
| I2 (generation went backwards) | 995/1000 | 99.5% |
| any invariant | 995/1000 | 99.5% |

| Time to failure (step index) | Runs | Median | p90 |
|---|---|---|---|
| first violation of any invariant (broke runs) | 873 | 92 | 250 |
| first break, min(I1, I3) (broke runs) | 873 | 191 | 432 |
| first stuck, I4 (stuck runs) | 631 | 248 | 505 |
### e1_control_no_cleanup.csv

| Run | Value |
|---|---|
| CSV sha256 | `d1284276f2f4dd0be8676c16543273b780544b027dc2b1d791cce372cca6b565` |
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
| broken at end (I1 or I3 after the last step) | 0/1000 | 0.0% |
| I2 (generation went backwards) | 1000/1000 | 100.0% |
| any invariant | 1000/1000 | 100.0% |

| Time to failure (step index) | Runs | Median | p90 |
|---|---|---|---|
| first violation of any invariant (broke runs) | 0 | n/a | n/a |
| first break, min(I1, I3) (broke runs) | 0 | n/a | n/a |
| first stuck, I4 (stuck runs) | 0 | n/a | n/a |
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
| heal stale writes | the subset of stale-pointer writes made during a Fix C heal pass, summed |

### Results

Raw data: [e2/](e2/)

### E2 ablation

Seeds 0-999 (1000 runs per config), steps 600, endpoints 3, k 3, cleanup_keep 1.

| Config | broke | stuck | broken at end | I2 | rejected writes | skipped deletes | heal attempts | stale-pointer writes | heal stale writes |
|---|---|---|---|---|---|---|---|---|---|
| none (buggy) | 873/1000 | 631/1000 | 541/1000 | 995/1000 | 0 | 0 | 0 | 1815 | 0 |
| A | 0/1000 | 0/1000 | 0/1000 | 0/1000 | 14018 | 0 | 0 | 0 | 0 |
| B | 643/1000 | 359/1000 | 274/1000 | 993/1000 | 0 | 1102 | 0 | 1916 | 0 |
| B (keep_newest=1) | 635/1000 | 348/1000 | 267/1000 | 995/1000 | 0 | 1295 | 0 | 1927 | 0 |
| C | 932/1000 | 398/1000 | 76/1000 | 997/1000 | 0 | 0 | 2468 | 4036 | 1738 |
| A+B | 0/1000 | 0/1000 | 0/1000 | 0/1000 | 13677 | 0 | 0 | 0 | 0 |
| A+C | 0/1000 | 0/1000 | 0/1000 | 0/1000 | 14763 | 0 | 825 | 0 | 0 |
| B+C | 791/1000 | 274/1000 | 53/1000 | 996/1000 | 0 | 1347 | 1560 | 3517 | 1540 |
| A+B+C | 0/1000 | 0/1000 | 0/1000 | 0/1000 | 14340 | 0 | 721 | 0 | 0 |

| CSV | sha256 |
|---|---|
| fixes_none.csv | `6a215a59ca55bb88fdc7ebe398ba7f31e239cdfd8f938ac0db8495b19e38504a` |
| fixes_A.csv | `7af7324c4818bd31f52e34de0308b55d314ded495672840a3ac2072f7e1145f7` |
| fixes_B.csv | `e2488e3c97f8176d4d2067967aa4d5653cf6a235c9093c82d2d6a36722cf2499` |
| fixes_B_keep_newest_1.csv | `9eb912bf368c078cfeee1239790f4d08692677a6d704f90225b19062d5b87697` |
| fixes_C.csv | `010e32fb9c7a010b47e3970d05b0cbfe50b65ef259b6f6d3d15473cd452ef6fe` |
| fixes_A_B.csv | `e07611f635d47894dfe46dc9b82dc9ae94b9464c4647edf475ece7212ecadf56` |
| fixes_A_C.csv | `58e1b727b2065b78733322e2d279528e7b48fba3027bf563f7e03b29bdd213d4` |
| fixes_B_C.csv | `c0e60e08e6319ca5a5b74037c9dde6e4e6f6f46702613e6f14a3a2c90313b758` |
| fixes_A_B_C.csv | `fed3c726a015c35e2d335a32a8e52f3f23259b8f29c982e4c375731ac787b4d6` |
### Interpretation (from the table only)

- **Fix A alone prevents every invariant violation in all 1000 runs**, with
  zero stale-pointer writes. In this model, A alone is sufficient. This
  supports finding 2 and does not contradict D8.
- **Fix B adds nothing measurable once A is on.** A and A+B have the same
  outcome (0 broke, 0 stuck, 0 I2), and B's conditional delete was refused
  0 times under A+B: with A on, it never found an active plan to protect.
  In this model B is defence in depth, not a needed part of the fix.
- **Fix B alone is not a fix.** It lowers broke, stuck and broken-at-end
  compared with no fix, but most runs still break. Under B every delete is
  conditional, so its breaks can only come from writes that point at an
  already-deleted plan; the stale-pointer writes column shows they happen at
  about the same volume as with no fix. This matches D8's "B alone is not
  enough".
- **keep_newest makes no clear difference:** B with `keep_newest=1` and
  with the default 3 give close counts. The runs are not paired (they
  diverge once cleanup behaves differently), so only the distributions
  can be compared.
- **Fix C alone does not prevent breaks; it shortens them.** Far fewer C
  runs end broken than with no fix (broken at end), but C breaks more runs
  than no fix (broke), and many C runs still have an endpoint that stays
  broken for 3 passes (stuck). The higher broke count is flagged, not
  explained: the table shows that a large share of C's stale-pointer writes
  are made during heal passes, but not whether those heals are why more
  runs break.
- **D9's "a heal may need a retry" is confirmed.** Under C and B+C, heal
  passes made stale-pointer writes (heal stale writes > 0): a heal wrote the
  generation it read at the start of its pass after that plan had already
  been deleted, leaving the endpoint broken for a later pass to repair. The
  column counts writes, not heal passes, so it does not give the fraction
  of heals that failed.
- **Heal attempts with A on (A+C, A+B+C) all come from stale reads:** those
  configurations never broke, so no endpoint ever pointed at a missing plan
  at a step boundary, yet heals were attempted (D9, second paragraph). With
  A on, no heal made a stale-pointer write.
- **stuck and broken-at-end measure different things.** With no fix, more
  runs are stuck than broken at end: some endpoints stayed broken for 3
  passes and recovered later. I4
  measures "not recovered within 3 passes"; broken-at-end measures "still
  broken when the run stopped".

## Regeneration check

When a change alters how a result is measured, the CSVs are regenerated and
compared with the last committed run, seed by seed: every column must match
except the ones the change is allowed to affect. The per-endpoint I4 counter
(D10, docs/incidents.md INC-1) may only change `stuck` and `first_I4`.
Output of `make regen-check` ([regeneration_check.md](regeneration_check.md)):

### Regeneration check against ef09794

Must match per seed: every shared column except stuck and first_I4 (violated compared without I4).

| CSV | runs | must-match columns | mismatches | stuck before | stuck after | delta | 1->0 | 0->1 | first_I4 moved |
|---|---|---|---|---|---|---|---|---|---|
| e1_buggy.csv | 1000 | 19 | 0 | 631 | 631 | +0 | 0 | 0 | 8 |
| e1_control_no_cleanup.csv | 1000 | 19 | 0 | 0 | 0 | +0 | 0 | 0 | 0 |
| fixes_none.csv | 1000 | 19 | 0 | 631 | 631 | +0 | 0 | 0 | 8 |
| fixes_A.csv | 1000 | 19 | 0 | 0 | 0 | +0 | 0 | 0 | 0 |
| fixes_B.csv | 1000 | 19 | 0 | 362 | 359 | -3 | 3 | 0 | 1 |
| fixes_B_keep_newest_1.csv | 1000 | 19 | 0 | 349 | 348 | -1 | 1 | 0 | 4 |
| fixes_C.csv | 1000 | 19 | 0 | 411 | 398 | -13 | 13 | 0 | 15 |
| fixes_A_B.csv | 1000 | 19 | 0 | 0 | 0 | +0 | 0 | 0 | 0 |
| fixes_A_C.csv | 1000 | 19 | 0 | 0 | 0 | +0 | 0 | 0 | 0 |
| fixes_B_C.csv | 1000 | 19 | 0 | 288 | 274 | -14 | 14 | 0 | 4 |
| fixes_A_B_C.csv | 1000 | 19 | 0 | 0 | 0 | +0 | 0 | 0 | 0 |

Columns added since ef09794: heal_stale_writes, broken_at_end
An earlier regeneration (after new CSV columns were added) matched the
first E1 run, commit `5f743db`, on every seed; its output is in commit
`ef09794`.
