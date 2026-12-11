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
