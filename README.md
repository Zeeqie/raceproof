# RaceProof

[![ci](https://github.com/Zeeqie/raceproof/actions/workflows/ci.yml/badge.svg)](https://github.com/Zeeqie/raceproof/actions/workflows/ci.yml)

A small rebuild of the DNS automation behind the October 2025 DynamoDB
outage in AWS us-east-1. It includes a deterministic simulator that reproduces
the race on demand, a fix based on conditional writes, and measurements of
both on an in-memory store, DynamoDB Local and real DynamoDB.

> Independent reproduction, not affiliated with or endorsed by AWS. The
> model is built from AWS's public post-event summary. The fixes are this
> project's own, not AWS's.

![Terminal recording: the simulator replays seed 8 in buggy mode and reports invariants I1, I2, I3 and I4 violated, with endpoint ep-1 stuck on deleted plan 7; the same seed with Fix A reports 16 rejected writes and no invariant violated](docs/demo.gif)

Seed 8 replayed in buggy mode, then with Fix A. This is real `make replay`
output, recorded from [docs/demo/demo.tape](docs/demo/demo.tape).

## Problem

Source: AWS's post-event summary,
[Summary of the Amazon DynamoDB Service Disruption in the Northern Virginia (US-EAST-1) Region](https://aws.amazon.com/message/101925/).
The summary below is a paraphrase.

DynamoDB's DNS records are managed by two kinds of automation. A **Planner**
publishes a new numbered "plan" (which load balancers an endpoint should
point to) every so often. Several independent **Enactors** each pick up the
latest plan and apply it, endpoint by endpoint.

- Before starting, an Enactor checks once that its plan is newer than the one already applied. It does not check again.
- One Enactor ran unusually slowly. Meanwhile the Planner kept publishing plans, and a second Enactor applied a much newer one.
- The second Enactor then ran **cleanup**, deleting plans many generations older than the one it had just applied.
- At about the same time, the slow Enactor wrote its old plan to the regional endpoint. Its one-time check was stale by then.
- Cleanup deleted that old plan even though it was now the active one. The endpoint was left with no IP addresses, in a state the automation could not repair on its own.

That is a time-of-check to time-of-use (TOCTOU) race combined with a
destructive cleanup that never asks what is live. This repo rebuilds that
mechanism (DNS is simulated as a table) and checks four invariants after
every step:

| Invariant | Meaning |
|---|---|
| I1 | every endpoint resolves to at least one IP |
| I2 | an endpoint's applied generation never goes backwards |
| I3 | the active plan of any endpoint is never deleted |
| I4 | after a fault, the system recovers within k passes without manual help |

## Timeline

The race as the buggy mode reproduces it. Generation numbers are illustrative.

```mermaid
sequenceDiagram
    participant P as Planner
    participant A as Enactor A (slow)
    participant B as Enactor B
    participant S as Store (plans + endpoint)
    participant R as Resolver

    P->>S: publish plan gen 10
    A->>S: one-time check: gen 10 newer than applied? yes
    Note over A: stalls (slow, retrying)
    P->>S: publish plans gen 11 to 20
    B->>S: one-time check: gen 20 newer than applied? yes
    B->>S: write endpoint = gen 20
    A->>S: write endpoint = gen 10 (check is stale, I2 broken)
    B->>S: cleanup: delete plans older than gen 20 (includes gen 10)
    Note over S: endpoint points at gen 10, which no longer exists
    R->>S: resolve endpoint
    S-->>R: active plan missing: zero IPs (I1 and I3 broken)
    Note over A,B: later passes find the active plan missing and stop (I4)
```

With **Fix A**, A's write is a compare-and-set checked at write time
("apply only if 10 is newer than the applied generation"). The store rejects
it, so the endpoint stays on gen 20. Cleanup is still age-only, but with A
an old plan can never become live again, so it never deletes a live one.

## Architecture

```mermaid
flowchart LR
    subgraph drivers [Drivers]
        SIM["sim.py: seeded scheduler (deterministic)"]
        THR["threaded.py: real threads + delays"]
    end
    subgraph actors [Actors]
        PL[Planner]
        EN["Enactors A, B, C + cleanup"]
        RS[Resolver]
    end
    SIM --> PL & EN
    THR --> PL & EN
    PL & EN & RS --> ST{{"Store interface"}}
    ST --> MEM[InMemoryStore]
    ST --> DDB["DynamoDBStore (ConditionExpression)"]
    DDB --> DL[("DynamoDB Local (tests, CI, E4)")]
    DDB --> AWS[("DynamoDB on AWS (one demo, then destroyed)")]
    CK["checker.py: invariants I1-I4"] -.reads.-> ST
```

| Piece | File | Role |
|---|---|---|
| Store interface | `src/raceproof/store.py` | plans and endpoints, plain and conditional operations |
| Backends | `in_memory.py`, `dynamodb.py` | the same contract, tested against both (`tests/test_store_contract.py`) |
| Actors | `planner.py`, `enactor.py`, `resolver.py` | generators that yield after every store operation |
| Simulator | `sim.py` | one seeded RNG picks who moves next, so a seed replays exactly |
| Threaded runner | `threaded.py` | the same actors on real threads, for real backends |
| Checker | `checker.py` | I1-I4 after every step (sim) or every sample (threaded) |
| Fixes | flags on the Enactor and store | **A** conditional write, **B** conditional delete + keep newest N, **C** self-heal |

## Quickstart

Needs Python 3.12 and make. No Docker or cloud account is needed for these three commands.

```sh
make test               # unit, store-contract and simulator tests
make e1                 # E1: 1000 seeded runs in buggy mode; rewrites experiments/e1_*.csv byte for byte
make replay SEED=8      # replay one failing seed with the last 40 steps of its trace
```

The other targets are `make e2` (ablation), `make ddb-up && make test-ddb`
(DynamoDB Local, needs Docker) and `make charts`. The AWS demo has no make
target; it is run by hand from [docs/aws-demo.md](docs/aws-demo.md).

## Results

All numbers are from this repo's own runs. The raw data is committed under
[experiments/](experiments/), and CI regenerates the simulator results,
summaries and charts and fails on any byte difference. Full tables, method
and limits are in [experiments/README.md](experiments/README.md).

| Where | Method (one line) | Buggy | Fix A | Main limit |
|---|---|---|---|---|
| Simulator (E1/E2) | deterministic, seeds 0-999, 600 steps, 3 endpoints | broke 873/1000 | 0/1000 | rates depend on the harness's tuning |
| DynamoDB Local (E4) | real threads, slow Enactor slow after its check, 40 runs per config, 3 s each | broke 37/40 | 0/40 | thread runs are not reproducible run by run |
| AWS DynamoDB, ap-southeast-1 | same runner over the internet, 10 runs per config | broken at end 4/10 | 0/10 | only 5.4 and 6.0 samples per run |

"Broke" means I1 or I3 was seen at some step or sample. "Broken at end" is
an exact check after the run stops. On AWS the monitor sampled too rarely
for "broke" to mean much, so broken at end is the AWS headline.

### Simulator: reproduction and ablation (E1, E2, E3)

![Simulator ablation chart](experiments/charts/e1_e2_ablation.svg)

| Config | broke | stuck | broken at end | I2 | skipped deletes | heal attempts |
|---|---|---|---|---|---|---|
| none (buggy) | 873/1000 | 631/1000 | 541/1000 | 995/1000 | 0 | 0 |
| A | 0/1000 | 0/1000 | 0/1000 | 0/1000 | 0 | 0 |
| B | 643/1000 | 359/1000 | 274/1000 | 993/1000 | 1102 | 0 |
| C | 932/1000 | 398/1000 | 76/1000 | 997/1000 | 0 | 2468 |
| A+B | 0/1000 | 0/1000 | 0/1000 | 0/1000 | 0 | 0 |
| A+B+C | 0/1000 | 0/1000 | 0/1000 | 0/1000 | 0 | 721 |

Method: the same 1000 seeds for every config; one Enactor is made slow with
a random weight per seed; cleanup keeps 1 plan below the applied one. All
nine configs are in [experiments/e2/ablation.md](experiments/e2/ablation.md).
Time to failure (E3), buggy mode: the median first break was at step 191
(p90 432) over the 873 runs that broke.

What the ablation says, in this model:

- **Fix A alone was sufficient**: 0/1000 on every invariant.
- **Fix B never triggered with A on**: 0 skipped deletes in A+B, because A
  stops the stale write that would make an old plan live. On its own, B
  lowered broke from 873/1000 to 643/1000 but did not stop the race. It is
  defence in depth for a write path that bypasses A.
- **Fix C bounds how long an outage lasts but breaks more runs on its own**.
  Broken at end fell from 541/1000 to 76/1000, but broke rose from 873/1000 to
  932/1000. In C alone, 1738 stale writes happened during heal passes;
  that fits D9's retry caveat, but the extra breaks were not attributed
  run by run.

### Real backends (E4)

![Broken at end on DynamoDB Local and AWS](experiments/charts/e4_broken_at_end.svg)

| Backend | Config | runs | broke | broken at end | I2 |
|---|---|---|---|---|---|
| DynamoDB Local | buggy, slow everywhere | 40 | 0/40 | 0/40 | 13/40 |
| DynamoDB Local | buggy, slow after check | 40 | 37/40 | 29/40 | 39/40 |
| DynamoDB Local | Fix A | 40 | 0/40 | 0/40 | 0/40 |
| DynamoDB Local | Fix A+B | 40 | 0/40 | 0/40 | 0/40 |
| AWS (ap-southeast-1) | buggy, slow after check | 10 | 6/10 | 4/10 | 3/10 |
| AWS (ap-southeast-1) | Fix A | 10 | 0/10 | 0/10 | 0/10 |

Method: `threaded.py` with injected delays. The two slow-Enactor models are
explained in DECISIONS.md D12: if the Enactor is slow everywhere, the race
window never opens. Limits: real threads, so no run can be replayed. On AWS
the monitor took 5.4 and 6.0 samples per run, 589.3 and 551.2 ms apart.

### Cost of the fix (E5)

![Write latency, plain vs conditional](experiments/charts/e5_write_latency.svg)

| Backend | plain write p50 / p95 ms | conditional write p50 / p95 ms | p50 diff ms | rejected writes |
|---|---|---|---|---|
| DynamoDB Local | 1.56 / 3.00 | 1.67 / 3.13 | 0.11 | 6.7% (Fix A), 5.8% (A+B) |
| AWS (ap-southeast-1) | 27.82 / 136.68 | 27.77 / 135.56 | -0.04 | 14.1% |

Method: every store call is timed in the threaded runs, and percentiles
are nearest-rank over all outcomes. Limit: AWS times include the
internet path from the client. A rejected write on AWS was slower (p50
65.58 ms against 26.21 ms for an accepted one); the likely reason is that it
returns an error response. The AWS demo made 5,483 requests, which
cost about 0.0095 MYR when priced with AWS's published rates
([cost_from_requests.md](experiments/aws_demo/aws/cost_from_requests.md)).

## Decisions

One line each; reasons and trade-offs are in [DECISIONS.md](DECISIONS.md).

| # | Decision |
|---|---|
| D1 | One plan generation per endpoint, not weighted load-balancer sets: the race only depends on which generation is live |
| D2 | Generator actors and a seeded scheduler, not threads with sleep(): any failing run can be replayed |
| D3 | One-time check before applying, as in the postmortem; here it checks the first endpoint only (simplification) |
| D4 | Cleanup is a step of the Enactor that just applied a plan, anchored to that generation |
| D5 | An Enactor stops when its endpoint's current plan is missing; this models the stuck state |
| D6 | Slowness, blocking and ordering all drawn from one seeded RNG in a fixed order |
| D7 | "Broke" (transient outage) and "stuck" (no recovery) reported separately |
| D8 | Conditional write and conditional delete in the store, not a lock around apply and cleanup |
| D9 | Fix C: self-heal by rolling forward with the generation read at pass start when the current plan is missing (may need a retry) |
| D10 | I4 recovery passes counted per endpoint |
| D11 | DynamoDBStore: strongly consistent reads, and a Scan for the latest generation |
| D12 | Threaded runs model the slow Enactor two ways: slow everywhere and slow after its check |
| D13 | CI: three jobs, everything pinned, results re-derived on every push |
| D14 | AWS demo: Terraform-owned tables, a measured request cap, guards in the script, destroyed after |

## Security

| Area | Measure |
|---|---|
| CI | no secrets and no cloud credentials. `permissions: contents: read` and `persist-credentials: false` |
| Supply chain | actions pinned by full commit SHA; container images (DynamoDB Local, gitleaks) pinned by digest; every Python package pinned with `==` via `constraints.txt` |
| Scans | pip-audit on every pinned dependency; gitleaks over the full git history, failing unless every commit was scanned |
| Store | `DynamoDBStore` refuses any non-local endpoint unless `allow_real_aws=True` is passed |
| Terraform | `allowed_account_ids` locks the provider to one account. Exact provider and Terraform pins, plus a lock file. State and tfvars are gitignored |
| AWS demo | runs only with an explicit approval variable, matching account, a non-root caller, and tagged on-demand tables. 80,000-request cap. Short-lived credentials exist only in a subshell. A boto3 pre-flight runs before apply. No account ID is in the repo |

## Incidents

Problems found while building and measuring, with timeline, root cause,
impact, fix and lesson: [docs/incidents.md](docs/incidents.md).

| # | One line |
|---|---|
| INC-1 | The stuck (I4) count used one counter for every endpoint. Made per endpoint, and a regeneration diff showed only "stuck" changed |
| INC-2 | A deletion mutant left invalid Python and was nearly counted as "killed". Mutants must compile |
| INC-3 | `make ddb-up` reported ready on an open port before DynamoDB Local could answer. Readiness is now an HTTP response |
| INC-4 | The AWS demo could not read the `aws login` session the CLI had checked. Credentials are now exported into a subshell, and a boto3 pre-flight runs before apply |

## Limitations

- **Rates are tuned to this harness.** They depend on the slow weight,
  cleanup depth, step count and timings, not on AWS's real system. They show
  that the race exists and that a fix removes it, not how often it happens
  in production.
- **The stuck mechanism (D5) is a modelling assumption.** It is how this
  model turns the postmortem's "could not recover" into code.
- **Only one endpoint is checked.** The one-time check looks at the first
  endpoint only (D3), so only that endpoint can get stuck.
- **Threaded runs are not reproducible**, and AWS sampling was sparse.
  Each threaded run is a one-off, and on AWS "broke" is a weak lower bound.
- **DynamoDB Local is not DynamoDB.** It has the same API, but its
  latency and internals are not AWS's. The AWS demo
  was one short run of 10 runs per config.
- **The AWS demo used an admin IAM user**, not a least-privilege role.
- **Installs are pinned by version, not by hash.** `pip --require-hashes`
  is not used.

## Next steps

- Run Fix B and A+B on AWS, and more than 10 runs per config.
- Compare Fix A with a lease plus fencing-token design under a stalled holder.
- Check every endpoint in the one-time check, and measure whether the race window shrinks but stays open.
- Run the demo from a least-privilege role (DynamoDB on two tables only) and pin installs by hash.

## License

License: MIT. See [LICENSE](LICENSE).
