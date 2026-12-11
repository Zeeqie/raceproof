### E2 ablation

Seeds 0-999 (1000 runs per config), steps 600, endpoints 3, k 3, cleanup_keep 1.

| Config | broke | stuck | broken at end | I2 | rejected writes | skipped deletes | heal attempts | stale-pointer writes | heal stale writes |
|---|---|---|---|---|---|---|---|---|---|
| none (buggy) | 873/1000 | 631/1000 | 541/1000 | 995/1000 | 0 | 0 | 0 | 1815 | 0 |
| A | 0/1000 | 0/1000 | 0/1000 | 0/1000 | 14018 | 0 | 0 | 0 | 0 |
| B | 643/1000 | 359/1000 | 274/1000 | 993/1000 | 0 | 1102 | 0 | 1916 | 0 |
| B (keep_newest=1) | 635/1000 | 348/1000 | 267/1000 | 995/1000 | 0 | 1295 | 0 | 1927 | 0 |
| C | 932/1000 | 398/1000 | 76/1000 | 997/1000 | 0 | 0 | 2468 | 4036 | 1738 |
| A+B | 0/1000 | 0/1000 | 0/1000 | 0/1000 | 13677 | 0 | 0 | 0 | 0 |
| A+C | 0/1000 | 0/1000 | 0/1000 | 0/1000 | 14763 | 0 | 825 | 0 | 0 |
| B+C | 791/1000 | 274/1000 | 53/1000 | 996/1000 | 0 | 1347 | 1560 | 3517 | 1540 |
| A+B+C | 0/1000 | 0/1000 | 0/1000 | 0/1000 | 14340 | 0 | 721 | 0 | 0 |

| CSV | sha256 |
|---|---|
| fixes_none.csv | `6a215a59ca55bb88fdc7ebe398ba7f31e239cdfd8f938ac0db8495b19e38504a` |
| fixes_A.csv | `7af7324c4818bd31f52e34de0308b55d314ded495672840a3ac2072f7e1145f7` |
| fixes_B.csv | `e2488e3c97f8176d4d2067967aa4d5653cf6a235c9093c82d2d6a36722cf2499` |
| fixes_B_keep_newest_1.csv | `9eb912bf368c078cfeee1239790f4d08692677a6d704f90225b19062d5b87697` |
| fixes_C.csv | `010e32fb9c7a010b47e3970d05b0cbfe50b65ef259b6f6d3d15473cd452ef6fe` |
| fixes_A_B.csv | `e07611f635d47894dfe46dc9b82dc9ae94b9464c4647edf475ece7212ecadf56` |
| fixes_A_C.csv | `58e1b727b2065b78733322e2d279528e7b48fba3027bf563f7e03b29bdd213d4` |
| fixes_B_C.csv | `c0e60e08e6319ca5a5b74037c9dde6e4e6f6f46702613e6f14a3a2c90313b758` |
| fixes_A_B_C.csv | `fed3c726a015c35e2d335a32a8e52f3f23259b8f29c982e4c375731ac787b4d6` |
