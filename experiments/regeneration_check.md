### Regeneration check against ef09794

Must match per seed: every shared column except stuck and first_I4 (violated compared without I4).

| CSV | runs | must-match columns | mismatches | stuck before | stuck after | delta | 1->0 | 0->1 | first_I4 moved |
|---|---|---|---|---|---|---|---|---|---|
| e1_buggy.csv | 1000 | 19 | 0 | 631 | 631 | +0 | 0 | 0 | 8 |
| e1_control_no_cleanup.csv | 1000 | 19 | 0 | 0 | 0 | +0 | 0 | 0 | 0 |
| fixes_none.csv | 1000 | 19 | 0 | 631 | 631 | +0 | 0 | 0 | 8 |
| fixes_A.csv | 1000 | 19 | 0 | 0 | 0 | +0 | 0 | 0 | 0 |
| fixes_B.csv | 1000 | 19 | 0 | 362 | 359 | -3 | 3 | 0 | 1 |
| fixes_B_keep_newest_1.csv | 1000 | 19 | 0 | 349 | 348 | -1 | 1 | 0 | 4 |
| fixes_C.csv | 1000 | 19 | 0 | 411 | 398 | -13 | 13 | 0 | 15 |
| fixes_A_B.csv | 1000 | 19 | 0 | 0 | 0 | +0 | 0 | 0 | 0 |
| fixes_A_C.csv | 1000 | 19 | 0 | 0 | 0 | +0 | 0 | 0 | 0 |
| fixes_B_C.csv | 1000 | 19 | 0 | 288 | 274 | -14 | 14 | 0 | 4 |
| fixes_A_B_C.csv | 1000 | 19 | 0 | 0 | 0 | +0 | 0 | 0 | 0 |

Columns added since ef09794: heal_stale_writes, broken_at_end
