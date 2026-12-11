### E2 ablation

Seeds 0-999 (1000 runs per config), steps 600, endpoints 3, k 3, cleanup_keep 1.

| Config | broke | stuck | I2 | rejected writes | skipped deletes | heal attempts | stale-pointer writes |
|---|---|---|---|---|---|---|---|
| none (buggy) | 873/1000 | 631/1000 | 995/1000 | 0 | 0 | 0 | 1815 |
| A | 0/1000 | 0/1000 | 0/1000 | 14018 | 0 | 0 | 0 |
| B | 643/1000 | 362/1000 | 993/1000 | 0 | 1102 | 0 | 1916 |
| B (keep_newest=1) | 635/1000 | 349/1000 | 995/1000 | 0 | 1295 | 0 | 1927 |
| C | 932/1000 | 411/1000 | 997/1000 | 0 | 0 | 2468 | 4036 |
| A+B | 0/1000 | 0/1000 | 0/1000 | 13677 | 0 | 0 | 0 |
| A+C | 0/1000 | 0/1000 | 0/1000 | 14763 | 0 | 825 | 0 |
| B+C | 791/1000 | 288/1000 | 996/1000 | 0 | 1347 | 1560 | 3517 |
| A+B+C | 0/1000 | 0/1000 | 0/1000 | 14340 | 0 | 721 | 0 |

| CSV | sha256 |
|---|---|
| fixes_none.csv | `480cc9ee2f93ced2ae4ff94b0beda031ca913c0c4299928c1a6dc3d228b8b9af` |
| fixes_A.csv | `c9d55515ff97c4d260aea8bce25c8eed94e5371f52c0279c8dfce8d35e93a01c` |
| fixes_B.csv | `83ffca517abb07708dc019cf7c8f7a4057c17b2e863fff8ae2cb2d8bcca31688` |
| fixes_B_keep_newest_1.csv | `69dd08bb2241fdf6625e45490dd7412c6c773616040f93e3005788d5509bc0eb` |
| fixes_C.csv | `69ad2f032ee9c68505fb5acc6cfed05dfc9f6950970cc954cb1e10107b5a11ae` |
| fixes_A_B.csv | `e637bd3b43fd7f64cdaa6733f397ba2585369380a976fd4fe4f37b7de6a9201c` |
| fixes_A_C.csv | `f039c90ad5f4bc61b26a42bc567d110ff18c6f38b848e1bd92a3841436204e1a` |
| fixes_B_C.csv | `72cbf0e296b870e3c8c9d9f9f006d336c259087bb9d5924b9958020e4b9af1b6` |
| fixes_A_B_C.csv | `12816cf7636cfac9eb665bcf16230cebdee6c27345b1a311e0c02711599a083b` |
