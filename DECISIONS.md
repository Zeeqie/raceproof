# Design decisions

Each entry: **X over Y because ...**

## D1. Single plan generation per endpoint over weighted load-balancer sets

Because the race only depends on which generation is active and whether its
plan still exists. Modelling weights and multiple load balancers per plan
would add code without changing the failure mode.

## D2. Generator-based actors and a seeded scheduler over threads with sleep()

Because threads make interleavings depend on the OS scheduler, so a failing
run can't be replayed. Each actor is a generator that yields after every
store operation; the scheduler picks who advances next from a seeded RNG.
Same seed, same interleaving, same result.

## D3. One-time check against the first endpoint over per-endpoint checks

Because that matches the postmortem's single pre-apply check. A per-endpoint
read-then-write check would narrow the race window but not close it (the
read can still be stale by the time of the write), and would hide the bug
being reproduced. The real fix is a check at write time (Fix A).

## D4. Cleanup as an opt-in Enactor step (cleanup_keep) over a separate actor

Because in the postmortem the Enactor that just finished applying a plan is
the one that runs cleanup, so cleanup is anchored to the generation it just
applied: delete every plan with generation < applied - cleanup_keep.
`None` (the default) disables cleanup, so tests of the apply loop alone keep
their exact step counts. Buggy cleanup deletes by age only and never checks
which plan an endpoint currently points at; Fix B adds that check.

## D5. Enactor aborts when its current plan is missing, over silently rolling forward

Because the postmortem says the inconsistent state blocked every Enactor
until an operator repaired it. To model that, an Enactor whose one-time
check passed reads the endpoint's current plan before writing (it rolls
forward from it). If that plan was deleted, the pass aborts with no write.
After the outage, every later pass aborts, so I4 (self-recovery) is violated
the same way it was in production. Without this step the model would
self-heal by accident and hide I4. Fix C will add the self-heal: when the
current plan is missing, apply the latest plan instead of giving up.

## D6. Slowness, blocking and ordering all drawn from one seeded RNG, over threads with injected sleeps

Because a single `random.Random(seed)` instance, consumed in a fixed order,
makes the whole run a pure function of the seed. Per run, the simulator draws
in this order:

1. `slow_enactor = rng.choice(["A", "B", "C"])`
2. `slow_weight = rng.uniform(0.02, 0.2)`. Each step picks the next actor with
   `rng.choices` using weights Planner 0.3, normal Enactor 1.0, slow Enactor
   `slow_weight`. A low weight means the scheduler rarely advances that
   Enactor, so its one-time check goes stale: that is what "slow" means here.
3. During the run, every time an Enactor asks whether a write is blocked, the
   answer is `rng.random() < 0.1`. A blocked write is retried later with the
   same generation, which widens the TOCTOU window.

Nothing reads the clock, the global `random` module, or set/hash ordering.
Replays are exact for a given Python version; CI pins 3.12.

## D7. Report broke and stuck separately, over one "failed" count

Because only a break on the checked endpoint gets stuck (D3, D5). A break on
any other endpoint can be repaired by the next normal pass, so "broke" (any
I1 or I3 at some step) and "stuck" (I4) measure different failures: a
transient outage versus one that needs manual repair. Merging them would
hide that difference.

## D8. Conditional write + conditional delete in the store, over a lock around apply and cleanup

**Fix A: compare-and-set at write time.** `set_endpoint_if_newer(ep, g)`
writes only if the endpoint's current generation is lower than `g`, and the
store checks this in the same operation as the write. The one-time check at
the start of a pass can go stale; a check inside the write cannot. A
rejected write ends the pass, and the pass skips cleanup, because a newer
plan has already won. In DynamoDB this is an `UpdateItem` with a
`ConditionExpression` (`attribute_not_exists(generation) OR generation <
:g`); a rejection surfaces as `ConditionalCheckFailedException`.

**Fix B: conditional delete, plus keep the newest N.**
`delete_plan_if_unused(g, endpoints)` deletes plan `g` only if no listed
endpoint points at it, checked in the same operation as the delete. Cleanup
also never deletes the newest `keep_newest` (3 in the simulator) plans it
listed. In DynamoDB this needs `TransactWriteItems`: one `ConditionCheck`
per endpoint item plus the `Delete` of the plan item, all-or-nothing. The
per-endpoint condition must be `attribute_not_exists(generation) OR
generation <> :g`: a comparison on a missing attribute (or a missing item)
evaluates to false, so a bare `generation <> :g` on a never-applied
endpoint would cancel every delete. A transaction holds at most 100
actions (check the current limit when implementing), so one conditional
delete covers at most 99 endpoints; more would need sharding or a
reference count on the plan.
Transactions also cost about twice the write capacity of plain writes.

**Fix B alone is not enough.** It only protects plans that are in use at
the moment of the delete. A stale writer can still point an endpoint at a
plan that was deleted earlier while unused ("write after delete"). Seed 8
with Fix B only shows exactly this. Fix A closes that path, because a stale
generation is always lower than what the endpoint already has.

**Why not a lock.** A lock does not remove the stale actor; it only makes
it wait. The failing Enactor in the postmortem was slow, which is exactly a
stalled lock holder. With a plain lock, everyone else blocks behind it.
With a lease, the lease expires, someone else proceeds, and the stalled
holder wakes up still believing it holds the lock and writes anyway. The
standard repair is a fencing token: a number that only goes up, checked by
the storage on every write. The plan generation already is that token, and
Fix A is the storage-side check, so the lock would add a dependency and
serialise all Enactors without adding safety.

## D9. Fix C: self-heal when the current plan is missing, over waiting for an operator

When the endpoint's current plan is missing, the Enactor carries on with
the generation it read at the start of the pass instead of aborting (the
stuck state modelled in D5). This does not prevent an outage; it is meant
to end one. The heal is not guaranteed on the first attempt: if the
Enactor is slow, the generation it read at the start may itself have been
deleted by the time it writes, so the heal can leave the endpoint pointing
at a missing plan again. The next pass retries with a newer read. Heals are
therefore bounded by retries, not guaranteed per attempt; E2 measures how
often this happens. With Fix A on, the healing writes are still
compare-and-set.

The trigger reads the first endpoint's generation and then its plan, so it
can fire on a stale read: the endpoint has already moved on and the old plan
was deleted safely. The heal is then harmless (with Fix A its writes are
rejected), but it means the `self_heals` counter counts heal attempts, not
outages repaired.

## D10. Count I4 recovery passes per endpoint, over one counter for the whole system

Because I4 is a property of one endpoint ("this endpoint did not recover"),
so the passes that count against it must start when that endpoint became
broken and reset when that endpoint heals. The first simulator used one
counter that started when any endpoint broke and reset only when every
endpoint was healthy, so separate short breaks that overlapped in time were
added together (docs/incidents.md INC-1).

Definition: an endpoint violates I4 when it has been broken (I1 or I3)
continuously while k complete Enactor passes finished, by any Enactor. A
pass counts even if it did nothing useful (it found the plan up to date,
aborted, or had a write rejected). I4 therefore means "not recovered within
k passes", not "never recovers". The simulator also records `broken_at_end`
(some endpoint broken after the last step), which is the closer measure of
"needs manual repair".

## D11. DynamoDBStore: strongly consistent reads and a Scan for the latest generation, over eventually consistent reads and a counter item

Every read in `DynamoDBStore` sets `ConsistentRead=True` (GetItem and Scan).
The race under study is already a stale-read bug: the Enactor's one-time
check goes stale while it works. An eventually consistent read could return
data that is stale before the Enactor even starts, which is a second source
of staleness the simulator does not model. Results on DynamoDB would then
mix the two, and a failure could not be traced to the TOCTOU alone.
Strongly consistent reads cost twice the read capacity of eventually
consistent ones; at this table size that is negligible.

The fixes do not depend on these reads being fresh. Fix A's condition
(`attribute_not_exists(#g) OR #g < :g`) and Fix B's per-endpoint
ConditionCheck are evaluated by DynamoDB at write time against the current
item, whatever the reader saw before. Consistent reads remove noise; the
conditions are what make the writes safe.

`latest_generation` and `list_generations` use a paginated, consistent Scan
of the plans table. A Scan reads every item, so its cost grows with the
number of plans kept. Alternatives:

| Option | Cost per call | Why not here |
|---|---|---|
| Scan (chosen) | all plan items | Plans stay few (cleanup), and it needs no extra item to keep in sync |
| Counter item updated on each put | one item | A second write per put; keeping counter and plans in step is its own race |
| Single-partition Query on a sort key | items in one partition | Puts every plan in one partition (hot key); a schema built for a demo |

If plan counts grew large, the Query layout would be the first change.

## D12. E4 runs the slow Enactor two ways ("all" and "after-check"), over one delay model

The threaded runner (`src/raceproof/threaded.py`) sleeps after every store
operation, and one Enactor sleeps much longer. Where that slowness falls
decides whether the race can happen at all:

- **all**: slow after every operation, including between "read latest" and
  the one-time check. By the time the slow Enactor checks, the fast ones
  have usually moved the first endpoint past its generation, so the check
  correctly stops it and it writes nothing.
- **after-check**: normal speed up to and including the check, slow from
  the check to the end of the pass. The check passes, then the writes come
  much later. This is the postmortem's shape: Enactor A was slow while
  applying, retrying endpoints, not while deciding.

A pilot of 3 buggy runs per model (scratch script, not committed, used only
to pick the design and N) broke 0 of 3 with "all" and 4 of 4 with
"after-check". Reporting only "after-check" would hide that the bug needs
the delay to land inside the check-to-use window; reporting only "all"
would say the bug barely exists. E4 therefore runs buggy mode under both
and the fixes under "after-check", the model where the bug actually fires.
The simulator (E1/E2) does not need this choice: its scheduler can pause
any actor between any two operations.

## D13. CI: three jobs, everything pinned, results re-derived on every push, over running tests only

`.github/workflows/ci.yml` runs on every push and pull request with
`permissions: contents: read` and no secrets or cloud credentials.

| Job | What it proves |
|---|---|
| sim | tests pass; `make e1 e2 e4-summary charts` regenerates the committed results and README charts byte for byte (`git diff --exit-code`, plus no untracked files); `make check-readme` finds every README Results number in a committed result |
| ddb | the store contract and the threaded Fix A test pass on DynamoDB Local (`make test-ddb`: fail, not skip) |
| security | no known vulnerability in any pinned dependency (pip-audit); no secret anywhere in git history (gitleaks) |

Choices:

- **Results are re-derived, not just tested.** Every number in the
  experiments README comes from the committed CSVs; regenerating them on a
  clean runner and diffing catches a code change that silently moves a
  result. E4's raw data cannot be regenerated (real threads), so CI rebuilds
  only its summary.
- **Exact Python patch version (3.12.15)**, the one the CSVs were made with.
  Python only guarantees that `random.seed()` and `random()` give the same
  sequence across versions; other methods the simulator uses (`choice`,
  `choices`, `uniform`) may change between releases. Patch releases are not
  expected to change them, but the check compares bytes, so pinning removes
  the doubt. A
  later bump is a deliberate change: rerun, regenerate, commit.
- **Pinned by content, not name.** Actions by full commit SHA (tag in a
  comment, resolved from the action's own repo); images by digest; Python
  packages by `==` in `pyproject.toml` plus `constraints.txt` for the
  transitive ones. A moved tag or a republished image cannot change what CI
  runs. Cost: updates are manual.
- **Same DynamoDB Local image in CI and locally.** The service container
  uses the digest from `docker-compose.yml`, and a step fails if the two
  differ. Bound to 127.0.0.1; readiness is the shared HTTP check (INC-3).
- **gitleaks as a pinned container, not the gitleaks GitHub Action.** The
  same image digest runs locally and in CI. It runs as the runner's uid so
  git accepts the checkout, and the step fails unless gitleaks reports
  scanning every commit, so a git error cannot pass as "no leaks".
- **pip-audit on `constraints.txt` with `--no-deps`**: audits exactly the
  pinned set, no resolution. Its own install is pinned at the top level only.
- **`persist-credentials: false`** on checkout: the job token is not left in
  `.git/config` for later steps (including the gitleaks container) to read.

Both scanners and actionlint are free and open source; GitHub-hosted
runners are free for public repositories.

## D14. AWS demo: Terraform-owned tables with local state, a measured cost ceiling, and guards in the script, over ad-hoc tables

One short demo on real DynamoDB (`ap-southeast-1`), then `terraform
destroy`. Runbook: docs/aws-demo.md.

- **Local Terraform state, gitignored**, over a remote backend. Remote state
  (an S3 bucket, plus locking) is for teams and long-lived infrastructure.
  Here one person applies once and destroys within the hour, and the remote
  backend would itself be AWS resources that cost money and outlive the
  demo. The risk of local state is losing it before `destroy`; the runbook
  covers that with a by-name delete and a verification that lists anything
  named `raceproof*` or tagged `project=raceproof`.
- **Exact versions** (`terraform = 1.16.1`, `hashicorp/aws = 6.75.0`) and a
  committed `.terraform.lock.hcl` with hashes for macOS arm64 and Linux
  amd64: the provider binary is verified, not just named.
- **`allowed_account_ids`** in the provider and an account check in the
  demo script: neither will touch an account other than the one passed in
  (`TF_VAR_allowed_account_id`, `RACEPROOF_AWS_ACCOUNT_ID`; never
  committed), whatever credentials happen to be active.
- **On-demand, no deletion protection, no point-in-time recovery**: nothing
  is billed when idle, `destroy` removes everything, and there are no
  backups left behind.
- **Tables reused and cleared between runs**, over fresh tables per run as
  in E4. Creating and deleting a table on AWS takes seconds to minutes, not
  milliseconds; tables created by a script are outside Terraform's state,
  so a crash would leave orphans that `destroy` does not know about. The
  script never creates or deletes tables: it checks they are on-demand and
  tagged `project=raceproof`, then clears their items (a consistent Scan of
  keys plus BatchWriteItem deletes) before each run and after the last.
  Clearing costs requests; they are counted in the estimate.
- **Approval by environment variable** (`RACEPROOF_I_APPROVE_AWS=1`), and
  no make target for the AWS run, so it cannot start by accident.
- **Cost measured, not guessed.** `scripts/aws_demo.py --target local` runs
  the same code, configs and run count on DynamoDB Local and counts every
  request by operation (a botocore hook in `DynamoDBStore`).
  `scripts/aws_cost.py` prices those counts from a committed snapshot of the
  AWS Price List API (`experiments/aws_demo/prices.json`, source URL inside)
  and converts at a fixed USD->MYR rate (4.176, Bank Negara Malaysia selling
  rate read 2026-12-11). It makes no network calls, so the estimate
  regenerates identically. Real DynamoDB adds network
  latency to every call, so the AWS run makes fewer requests in the same
  time: the local count is an upper bound. Where the docs are silent (does a
  delete of a missing item, or a ConditionCheck, consume a unit?) the
  estimate assumes it does.
- **A hard request cap** (`--max-requests`, default 80,000): the script stops
  before a run that could pass it. The cap sits above the dry run's total
  plus 1.5x its largest run (a test checks this against the committed dry
  run). Ceiling cost at the cap, pricing every request as a 25-item batch
  write, is in cost_estimate.md.
- **Dry-run variance, disclosed.** The dry run was run twice: the first,
  with the cap overridden, made 58,453 requests and was overwritten; the
  committed second made 64,524 (threaded runs are not reproducible). The
  first cap considered, 60,000, would have stopped the dry run early;
  80,000 was chosen after measuring.
- **Free plan.** AWS states that a Free plan account is not charged unless
  it upgrades to the Paid plan; usage is paid from its credits, and the
  account closes when the credits or 6 months run out. DynamoDB's always-free
  allowance (25 RCU/WCU) covers provisioned capacity only, not on-demand, so
  this demo draws down credits by the estimated amount.
