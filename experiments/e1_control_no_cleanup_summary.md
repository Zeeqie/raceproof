### e1_control_no_cleanup.csv

| Run | Value |
|---|---|
| CSV sha256 | `f95c350952e2d18352937d113e810c45a15768f23185b4f0e05a48c9201eb5f5` |
| Seeds | 0-999 (1000 runs) |
| Steps | 600 |
| Endpoints | 3 |
| k | 3 |
| cleanup_keep | none (cleanup off) |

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
