# Design decisions

Each entry: **X over Y because ...**

## D1. Single plan generation per endpoint over weighted load-balancer sets

Because the race only depends on which generation is active and whether its
plan still exists. Modelling weights and multiple load balancers per plan
would add code without changing the failure mode.
