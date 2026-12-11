### e1_buggy.csv

| Run | Value |
|---|---|
| CSV sha256 | `480cc9ee2f93ced2ae4ff94b0beda031ca913c0c4299928c1a6dc3d228b8b9af` |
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
| I2 (generation went backwards) | 995/1000 | 99.5% |
| any invariant | 995/1000 | 99.5% |

| Time to failure (step index) | Runs | Median | p90 |
|---|---|---|---|
| first violation of any invariant (broke runs) | 873 | 92 | 250 |
| first break, min(I1, I3) (broke runs) | 873 | 191 | 432 |
| first stuck, I4 (stuck runs) | 631 | 245 | 505 |
