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
