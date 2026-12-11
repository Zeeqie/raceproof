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
