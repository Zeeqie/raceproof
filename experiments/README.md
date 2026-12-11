# Experiments

All raw data in this folder is produced by `make` targets. E1, E2 and the
regeneration check are byte-for-byte reproducible: running a target twice
gives identical files (same sha256). E4/E5 are not: they run real threads
against DynamoDB Local, so a rerun gives different raw numbers; only their
summary is reproducible from the committed raw files (`make e4-summary`).
The AWS demo is the same: one real run, raw files committed, summaries
regenerated from them. Every number in the tables below is script output, copied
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

## E4 (real backend) and E5 (cost of the fix), DynamoDB Local

### Method

| Item | Value |
|---|---|
| Command | `make ddb-up && make e4 && make ddb-down` (local Docker only, no AWS account) |
| Backend | `DynamoDBStore` on DynamoDB Local, image pinned by digest in `docker-compose.yml`; fresh tables per run |
| Runner | `src/raceproof/threaded.py`: the same `Planner` and `Enactor` code as the simulator, on real threads: 1 planner, 3 Enactors, 1 monitor |
| Run length | 3 s per run (`E4_DURATION`) |
| Runs | 40 per config (`E4_RUNS`), seeds 0-39, configs interleaved per seed |
| Why 40 | a pilot run (scratch script, not committed) took about 3.05 s; 4 configs x 40 runs x ~3.1 s is about 8.5 min, inside a 10 min budget |
| Configs | buggy with the slow Enactor slow on every op (`none/all`); buggy, Fix A and Fix A+B with it slow only from its one-time check on (`after-check`), see DECISIONS.md D12 |
| Delays | planner 10-30 ms between plans; normal Enactor 1-5 ms after each op; slow Enactor base 50-150 ms per run, x0.5-1.5 per op; blocked-write probability 0.1; `cleanup_keep=1`, Fix B keep-newest 3 (same as the simulator) |
| Seed | fixes the slow Enactor, its delay and every delay and blocked-write draw (one `Random` per thread); logged per run |
| Raw data | `e4/runs.csv` (one row per run), `e4/latency.csv.gz` (one row per timed call), `e4/environment.json` |
| Tables | `scripts/e4_summary.py experiments/e4`, copied verbatim below from `e4/summary.md` |

### Detection

A monitor thread runs `check()` in a loop with a 2 ms pause; one sample is
15 consistent reads for 3 endpoints, so the real gap between samples is
longer (measured, in the table). `check()` reads an
endpoint and its plan in separate requests while other threads write, so a
break it reports is confirmed by re-reading: endpoint (g), plan g missing,
endpoint still g. Flags that fail the re-read are counted as "unconfirmed
samples" and not as breaks. After all threads join, a final `check()` runs
with nothing else writing, so `broken at end` is exact.

### Limits

- **Not reproducible run by run.** The seed fixes delays, not the
  interleaving: the OS scheduler and DynamoDB Local decide that. Compare
  configs as rates over 40 runs, not seed against seed.
- **"broke" is a lower bound.** A break shorter than the gap between
  samples can be missed. A break still present at the end is counted even
  if no sample saw it.
- **I4 is not measured here**; `broken at end` is the closest measure.
- **Latency is DynamoDB Local's, not AWS's.** DynamoDB Local is a Java
  process in a Docker VM on one laptop: no network, no replication, no
  service-side throttling. The absolute numbers say nothing about real
  DynamoDB; only the comparison within this setup is meaningful. Calls
  are timed as the caller sees them (request, response, and for a failed
  condition botocore raising the exception), while four other threads use
  the same server.
- **E5 compares different runs.** Unconditional calls come from buggy runs,
  conditional ones from Fix A and A+B runs; load differs between them.

### Results

Raw data: [e4/](e4/). Output of `make e4-summary` ([e4/summary.md](e4/summary.md)):

### E4/E5 environment

| Item | Value |
|---|---|
| date_utc | `2026-12-11T09:08:07Z` |
| os | `macOS-26.5-arm64-arm-64bit` |
| machine | `arm64` |
| cpu | `Apple M1` |
| cpu_count | `8` |
| python | `3.12.15` |
| boto3 | `1.44.23` |
| botocore | `1.44.23` |
| dynamodb_local_image | `amazon/dynamodb-local@sha256:6ada631ec7aa5fc83446855eb17233e3dad184fec47477e8140c6c569cfe0c86` |
| docker_server | `29.7.2` |
| endpoint | `http://127.0.0.1:8000` |
| runs_per_config | `40` |
| duration_s | `3.0` |
| endpoints | `3` |
| cleanup_keep | `1` |
| keep_newest | `3` |
| planner_interval_ms | `[10.0, 30.0]` |
| normal_delay_ms | `[1.0, 5.0]` |
| slow_delay_ms | `[50.0, 150.0]` |
| slow_jitter | `[0.5, 1.5]` |
| block_probability | `0.1` |
| monitor_interval_ms | `2.0` |

### E4 (real backend): per config

| Config | runs | broke | broken at end | I2 | runs with unconfirmed samples | first break s (median) | samples/run (mean) | sample gap ms (mean) | plans/run (mean) | passes/run (mean) | rejected writes/run (mean) | skipped deletes/run (mean) | wall s/run (mean) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| none/all | 40 | 0/40 | 0/40 | 13/40 | 0/40 | - | 144.5 | 20.9 | 124.1 | 150.9 | 0.0 | 0.0 | 3.01 |
| none/after-check | 40 | 37/40 | 29/40 | 39/40 | 11/40 | 0.19 | 132.0 | 23.0 | 123.5 | 287.6 | 0.0 | 0.0 | 3.01 |
| A/after-check | 40 | 0/40 | 0/40 | 0/40 | 0/40 | - | 144.9 | 20.8 | 124.0 | 188.1 | 24.9 | 0.0 | 3.01 |
| A+B/after-check | 40 | 0/40 | 0/40 | 0/40 | 0/40 | - | 139.9 | 21.5 | 123.7 | 175.6 | 20.7 | 0.0 | 3.01 |

### E5 (cost of the fix)

#### Latency per call (ms), DynamoDB Local

| Operation | outcome | calls | mean | p50 | p95 | from configs |
|---|---|---|---|---|---|---|
| set_endpoint | done | 21749 | 1.71 | 1.56 | 3.00 | none/all, none/after-check |
| set_endpoint_if_newer | ok | 27317 | 1.82 | 1.66 | 3.12 | A/after-check, A+B/after-check |
| set_endpoint_if_newer | rejected | 1823 | 1.89 | 1.72 | 3.23 | A/after-check, A+B/after-check |
| set_endpoint_if_newer | all | 29140 | 1.83 | 1.67 | 3.13 | A/after-check, A+B/after-check |
| delete_plan | done | 14989 | 1.74 | 1.58 | 3.01 | none/all, none/after-check, A/after-check |
| delete_plan_if_unused | ok | 4934 | 3.29 | 3.14 | 4.50 | A+B/after-check |

#### Extra latency of the conditional operation (all outcomes)

| Fix | unconditional | conditional | mean diff ms | p50 diff ms | p95 diff ms |
|---|---|---|---|---|---|
| Fix A write | set_endpoint | set_endpoint_if_newer | 0.12 | 0.11 | 0.12 |
| Fix B delete | delete_plan | delete_plan_if_unused | 1.55 | 1.55 | 1.49 |

#### Rejections (Fix A) and skipped deletes (Fix B)

| Config | conditional writes | rejected | rejected % | conditional deletes | skipped | skipped % |
|---|---|---|---|---|---|---|
| A/after-check | 14783 | 996 | 6.7 | 0 | 0 | - |
| A+B/after-check | 14357 | 827 | 5.8 | 4934 | 0 | 0.0 |

### Interpretation (from the tables only)

- **The race reproduces on a real backend, but only when the delay is in
  the check-to-use window.** Buggy with the slow Enactor slow from its check
  on: 37/40 runs broke (an endpoint pointed at a deleted plan), 29/40 were
  still broken at the end. Slow on every op: 0/40 broke. Same code, same
  seeds; only where the delay falls differs (D12).
- **Fix A: 0/40 broke, 0/40 I2, with and without Fix B**, against 37/40
  without it under the same delay model.
- **Cost of Fix A: a 0.12 ms higher mean write** (p50 +0.11 ms) on
  DynamoDB Local, and 6.7% of conditional writes rejected (5.8% with B).
  A rejection ends the pass, so those passes do no further writes.
- **Cost of Fix B: about twice the delete latency** (+1.55 ms mean,
  p50 3.14 vs 1.58 ms): a transaction with one condition check per endpoint
  against a single delete.

Surprises, flagged and not explained away:

- **Fix B never refused a delete** (0 of 4934 skipped). With Fix A on, no
  plan in use was ever old enough to be cleaned up, the same as in the
  simulator's E2 (B on top of A was never triggered). Here B costs latency
  and prevented nothing.
- **Buggy, slow on every op: 13/40 runs had an endpoint's generation go
  backwards (I2) yet 0 broke.** The stale write happened, but the plan it
  pointed at was not deleted while it was active. I2 alone is not an
  outage.
- **8 of the 37 buggy after-check runs that broke had recovered by the
  end**, so not every break here is permanent. The simulator shows the same
  pattern (E2 no fix: 873 broke, 541 broken at end). Which pass repaired
  them was not traced per run.
- **Buggy after-check runs completed about 1.5 to 1.9 times as many passes**
  as the other configs (287.6 per run). A run that is stuck aborts each pass
  after three reads, so passes are short. Passes per run is not a measure
  of useful work.
- **The re-read mattered only in buggy after-check runs**: 11/40 had at
  least one sample where `check()` flagged a break that the re-read did
  not confirm. No run's break was found only by the final check.

## AWS demo: E4 on real DynamoDB (ap-southeast-1)

### Method

| Item | Value |
|---|---|
| Runbook | [docs/aws-demo.md](../docs/aws-demo.md); decisions D14, incident INC-4 |
| Infrastructure | `terraform/`: two on-demand tables, created for the run and destroyed right after (`list-tables` empty, tag search `[]`) |
| Runner | the same `threaded.py` as E4, through `scripts/aws_demo.py --target aws` |
| Configs | buggy and Fix A, slow Enactor slow after its check (D12); 10 runs each, seeds 0-9, interleaved; 3 s per run |
| Between runs | tables reused and cleared (Scan + BatchWriteItem), not recreated (D14) |
| Credentials | short-lived `aws login` session, exported to the demo process only; boto3 pre-flight before apply (INC-4) |
| Guards | approval variable, account match, not root, tables on-demand and tagged, 80,000-request cap |
| Client | the laptop (Malaysia) to `ap-southeast-1` over the internet |
| Raw data | [aws_demo/aws/](aws_demo/aws/): `runs.csv`, `latency.csv.gz`, `requests.json`, `environment.json` (no account ID) |
| Tables | `scripts/e4_summary.py experiments/aws_demo/aws` and `scripts/aws_cost.py`, copied verbatim below |

### Limits

- **One run of 10 runs per config.** Rates are from 10 runs; not
  reproducible run by run (same reasons as E4).
- **Sparse sampling.** On AWS the monitor sampled only 5.4 (buggy) and 6.0
  (Fix A) times per run, with a mean gap of 589.3 and 551.2 ms between
  samples, because every read crosses the internet. A break that starts and
  heals between two samples is never seen, so "broke" is a weak lower bound.
  `broken at end` comes from an exact final check after the run stops and
  is the number to rely on.
- **Latency includes the internet path** from the laptop to the region, so
  it is not DynamoDB's own latency and not comparable to E4's absolute
  numbers.
- **Cost here is calculated from counted requests**, not read from the AWS
  bill, which appears later.
- **Fix B was not run on AWS** (not in the demo's configs).

### Results

### E4/E5 environment

| Item | Value |
|---|---|
| date_utc | `2026-12-11T17:19:31Z` |
| os | `macOS-26.5-arm64-arm-64bit` |
| python | `3.12.15` |
| boto3 | `1.44.23` |
| runs_per_config | `10` |
| target | `aws` |
| region | `ap-southeast-1` |
| duration_s | `3.0` |
| max_requests | `80000` |

### E4 (real backend): per config

| Config | runs | broke | broken at end | I2 | runs with unconfirmed samples | first break s (median) | samples/run (mean) | sample gap ms (mean) | plans/run (mean) | passes/run (mean) | rejected writes/run (mean) | skipped deletes/run (mean) | wall s/run (mean) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| none/after-check | 10 | 6/10 | 4/10 | 3/10 | 1/10 | 0.90 | 5.4 | 589.3 | 38.3 | 19.6 | 0.0 | 0.0 | 3.26 |
| A/after-check | 10 | 0/10 | 0/10 | 0/10 | 0/10 | - | 6.0 | 551.2 | 37.9 | 16.9 | 5.9 | 0.0 | 3.35 |

### E5 (cost of the fix)

#### Latency per call (ms), AWS DynamoDB (ap-southeast-1)

| Operation | outcome | calls | mean | p50 | p95 | from configs |
|---|---|---|---|---|---|---|
| set_endpoint | done | 324 | 50.42 | 27.82 | 136.68 | none/after-check |
| set_endpoint_if_newer | ok | 360 | 48.55 | 26.21 | 132.20 | A/after-check |
| set_endpoint_if_newer | rejected | 59 | 68.83 | 65.58 | 140.26 | A/after-check |
| set_endpoint_if_newer | all | 419 | 51.41 | 27.77 | 135.56 | A/after-check |
| delete_plan | done | 667 | 47.05 | 26.13 | 133.42 | none/after-check, A/after-check |

#### Extra latency of the conditional operation (all outcomes)

| Fix | unconditional | conditional | mean diff ms | p50 diff ms | p95 diff ms |
|---|---|---|---|---|---|
| Fix A write | set_endpoint | set_endpoint_if_newer | 0.99 | -0.04 | -1.12 |
| Fix B delete | delete_plan | delete_plan_if_unused | - | - | - |

#### Rejections (Fix A) and skipped deletes (Fix B)

| Config | conditional writes | rejected | rejected % | conditional deletes | skipped | skipped % |
|---|---|---|---|---|---|---|
| A/after-check | 419 | 59 | 14.1 | 0 | 0 | - |

### AWS demo: cost from the run's own request counts

Requests counted by the AWS run itself (`20` of `20` runs, stopped early: `None`): **5483**, against **64524** in the local dry run (8.5%). Same unit rules as the estimate. This is a calculation from counted requests, not the AWS bill.

| Operation | requests | units each | units | type |
|---|---|---|---|---|
| BatchWriteItem | 43 | 365 items total | 365 | WRU |
| DeleteItem | 667 | 1 | 667 | WRU |
| DescribeTable | 2 | 0 (control plane) | 0 | - |
| GetItem | 2557 | 1 | 2557 | RRU |
| ListTagsOfResource | 2 | 0 (control plane) | 0 | - |
| PutItem | 1086 | 1 | 1086 | WRU |
| Scan | 707 | 1 | 707 | RRU |
| UpdateItem | 419 | 1 | 419 | WRU |

Scan units: at most 40 plans in a run x 64 B = 2560 B, ceil(/4096) = 1 RRU per Scan.

| Item | Value |
|---|---|
| Price per RRU (ap-southeast-1, on-demand Standard) | 0.0000001425 USD |
| Price per WRU | 0.0000007100 USD |
| Price source | AWS Price List API, `https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonDynamoDB/20261210175451/ap-southeast-1/index.json` (publicationDate 2026-12-10T17:54:51Z) |
| Reads | 3264 RRU x 1.425e-07 = 0.000465 USD |
| Writes | 2537 WRU x 7.1e-07 = 0.001801 USD |
| **Total** | **0.002266 USD = 0.0095 MYR** |
| USD->MYR | 4.176 (Bank Negara Malaysia selling rate, read 2026-12-11) |
| Estimate (local dry run, upper bound) | 0.017144 USD = 0.0716 MYR |

### Interpretation (from the tables only)

- **The race reproduces on real DynamoDB.** Broken at end (exact final
  check): buggy 4/10, Fix A 0/10. The sampled numbers point the same way
  but are weak lower bounds (5.4 and 6.0 samples per run, see Limits):
  buggy 6/10 broke at some sample and 3/10 had a generation go backwards;
  Fix A 0/10 on both.
- **Fix A cost no measurable latency here.** Conditional against plain
  write: mean +0.99 ms, p50 -0.04 ms, p95 -1.12 ms, against a p50 of
  27.82 ms per plain write. The difference is smaller than the noise of the network
  path. 14.1% of conditional writes were rejected (E4 on DynamoDB Local:
  6.7%).
- **Rejected conditional writes are slower**: p50 65.58 ms against
  26.21 ms for accepted ones (59 rejected calls). A rejected write comes
  back as an error response (`ConditionalCheckFailedException`), which is
  the likely reason; the split of that time was not measured.
- **Far fewer requests than estimated**: 5,483, 8.5% of the local dry run's
  64,524, so 0.0095 MYR by the same rules against an estimate of
  0.0716 MYR. A plain write took p50 27.82 ms here against 1.56 ms on
  DynamoDB Local (E4), so each 3 s
  run does fewer passes (19.6 and 16.9 per run, against 287.6 and 188.1 in
  E4) and the monitor fewer samples.

Surprises, flagged and not explained away:

- **First break came later than in E4** (median 0.90 s against 0.19 s), as
  expected with 551.2 to 589.3 ms between samples; the true time of the break
  is anywhere in that gap.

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
