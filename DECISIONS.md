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
