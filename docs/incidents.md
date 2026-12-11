# Incidents

Things that went wrong while building and measuring this project. Each
entry: timeline, root cause, impact, fix, lesson.

## INC-1: the stuck (I4) count used one counter for every endpoint

**Timeline** (all 2026-12-11)

| Commit | Event |
|---|---|
| `192e927` | Simulator added. It counts recovery passes from the moment any endpoint breaks and resets only when every endpoint is healthy. |
| `5f743db` | E1 published with stuck = 631/1000 for the buggy configuration. |
| `ef09794` | E2 published. Fix C showed 411/1000 stuck, but a trace of seed 0 showed separate short breaks chaining into one "stuck" stretch, and a diagnostic run (scratch script, not committed) found no single endpoint broken for more than 58 steps under Fix C. The experiments README flagged every stuck column as an upper bound and said E1's 631 was inflated, because only 541 runs ended broken. |
| commit adding this entry | Counter made per endpoint (DECISIONS.md D10). E1 and E2 regenerated; `make regen-check` compared every seed with `ef09794`. |

**Root cause.** The checker evaluates I4 per endpoint, but the simulator fed
it one system-wide pass count. Breaks on different endpoints that overlapped
in time were added together.

**Impact (measured by `make regen-check`).** The stuck count went down by
between 0 and 14 runs per configuration and never went up. The buggy E1
count did not change (631/1000); 8 of its runs reached I4 later. broke, I2
and first_I1 to first_I3 were unaffected: 0 mismatches in all 11 CSVs.

**The diagnosis at `ef09794` overstated the impact.** The mechanism was right,
but two claims were wrong:

- "The stuck counts for Fix C cannot be used": the per-endpoint count for
  Fix C is 398/1000, against 411 before.
- "E1's 631 is inflated, because only 541 runs end broken": the gap is
  endpoints that stayed broken for k=3 passes and then recovered later.
  k=3 passes is short compared with how long breaks last, so I4 measures
  "not recovered within k passes", not "never recovers".

**Fix.** Per-endpoint pass counts (D10); new `broken_at_end` column for "still
broken when the run ends"; `scripts/check_regeneration.py` and
`make regen-check` to prove that only the stuck outcome changed.

**Lesson.** Size a suspected measurement bug by fixing it and diffing the
results before stating how big it is. A diagnostic that finds a mechanism
does not show how much that mechanism contributes.

## INC-2: an invalid mutant was nearly counted as killed

**Timeline** (2026-12-11, while preparing `c7944d9`)

| Step | Event |
|---|---|
| 1 | Mutation check of the fixes: each mutant applied, test suite run, file restored. |
| 2 | Mutant M8 deleted the line `self.self_heals += 1`. That left `if heal:` with an empty body, so the module failed to import. pytest reported "6 errors", not test failures. |
| 3 | Noticed that the result said "errors" where every other mutant said "failed". Re-ran M8 with the line replaced by `pass`: 4 tests failed, so the mutant was killed properly. |

**Root cause.** A deletion mutant must leave valid Python. Deleting the only
statement in a block produces a syntax error, which every test "detects"
without checking anything.

**Impact.** None on the code or the results. Had it gone unnoticed, the
mutation table would have claimed a test for the heal counter that had not
been demonstrated.

**Fix.** Replace a deleted statement with `pass`, and read the pytest summary
line: a mutant counts as killed only when tests fail, not when collection
errors.

**Lesson.** Check that a mutant compiles before trusting what the suite says
about it.

## INC-3: `make ddb-up` reported ready before DynamoDB Local could answer

**Timeline** (all 2026-12-11, before any commit of the DynamoDB backend)

| Run | Event |
|---|---|
| 1 | `make ddb-up` waits for TCP port 8000 to accept a connection, prints "up". `make test-ddb`: 43 passed, 1 error. The first test's CreateTable got `ConnectionClosedError` (remote end closed the connection without a response) after 4 attempts. |
| 2 | Same sequence with the image already pulled: same single error on the same first test. |
| 3 | Wait replaced by `scripts/wait_for_ddb.py` (wait for an HTTP response). 44 passed. |

**Root cause.** Docker Desktop's port forwarder on the host accepts TCP
connections as soon as the container starts, before the Java server inside
is listening. The readiness check tested "port open", and the tests then
used it as "server ready": a time-of-check to time-of-use gap in the test
harness itself.

**Impact.** None on results; it made `make test-ddb` fail on its first test
right after `make ddb-up`. No numbers were produced against DynamoDB yet.

**Fix.** Readiness means the server returned an HTTP response (any status;
a bare POST gets 400). A dropped connection means not ready; retry every
0.5 s up to 60 s. The check lives in `raceproof.ddb_local.is_ready` and
is shared by `make ddb-up` (`scripts/wait_for_ddb.py`), the contract-test
fixture (which had the same port-only check, deciding skip vs run) and E4.

**Lesson.** A readiness check must exercise the same path the user takes,
not a cheaper proxy for it.

## INC-4: the AWS demo could not read the `aws login` session; the pre-flight had checked a different path

**Timeline** (all 2026-12-12, before any commit of AWS results)

| Step | Event |
|---|---|
| Pre-flight | `aws sts get-caller-identity` (AWS CLI) succeeded: live session, IAM user, Free plan. |
| Plan, apply | Plan exactly 2 to add; `terraform apply` created the two tables (11 s). |
| Demo | `scripts/aws_demo.py --target aws` failed while creating its boto3 client: `MissingDependencyException: Using the login credential provider requires an additional dependency ... "botocore[crt]"`. |
| Destroy | Ran anyway (chained after the demo): 2 destroyed. `list-tables` empty, tag search `[]`, Terraform state empty. |

**Root cause.** The pre-flight proved the credentials work through the AWS
CLI, but the demo uses boto3. The CLI bundles the native library that reads
an `aws login` session; boto3 needs it installed separately (`botocore[crt]`).
The check tested a cheaper proxy instead of the path the code takes, the
same mistake as INC-3.

**Impact.** No DynamoDB request was sent: the failure happened before the
first one, so the cost was 0 requests / RM0. The two tables existed, empty,
for under a minute (on-demand tables cost nothing idle). The script's
guards (account check, tag check) never ran.

**Fix.** The CLI exports its short-lived credentials as environment
variables in a subshell around each command
(`aws configure export-credentials --format env`), so boto3 reads them from
the environment and they vanish when the command ends; nothing is added to
the dependencies. A boto3 pre-flight (`aws_demo.py --target aws --preflight`:
same client, one STS call through boto3, account and not-root checks) runs
before `terraform apply`, with the same subshell; if it fails, nothing is
applied.

**Lesson.** A pre-flight check proves only the path it exercises. Check
with the same library and credential source the real run will use.
