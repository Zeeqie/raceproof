### E4/E5 environment

| Item | Value |
|---|---|
| date_utc | `2026-12-11T09:08:07Z` |
| os | `macOS-26.5-arm64-arm-64bit` |
| machine | `arm64` |
| cpu | `Apple M1` |
| cpu_count | `8` |
| python | `3.12.15` |
| boto3 | `1.44.23` |
| botocore | `1.44.23` |
| dynamodb_local_image | `amazon/dynamodb-local@sha256:6ada631ec7aa5fc83446855eb17233e3dad184fec47477e8140c6c569cfe0c86` |
| docker_server | `29.7.2` |
| endpoint | `http://127.0.0.1:8000` |
| runs_per_config | `40` |
| duration_s | `3.0` |
| endpoints | `3` |
| cleanup_keep | `1` |
| keep_newest | `3` |
| planner_interval_ms | `[10.0, 30.0]` |
| normal_delay_ms | `[1.0, 5.0]` |
| slow_delay_ms | `[50.0, 150.0]` |
| slow_jitter | `[0.5, 1.5]` |
| block_probability | `0.1` |
| monitor_interval_ms | `2.0` |

### E4 (real backend): per config

| Config | runs | broke | broken at end | I2 | runs with unconfirmed samples | first break s (median) | samples/run (mean) | sample gap ms (mean) | plans/run (mean) | passes/run (mean) | rejected writes/run (mean) | skipped deletes/run (mean) | wall s/run (mean) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| none/all | 40 | 0/40 | 0/40 | 13/40 | 0/40 | - | 144.5 | 20.9 | 124.1 | 150.9 | 0.0 | 0.0 | 3.01 |
| none/after-check | 40 | 37/40 | 29/40 | 39/40 | 11/40 | 0.19 | 132.0 | 23.0 | 123.5 | 287.6 | 0.0 | 0.0 | 3.01 |
| A/after-check | 40 | 0/40 | 0/40 | 0/40 | 0/40 | - | 144.9 | 20.8 | 124.0 | 188.1 | 24.9 | 0.0 | 3.01 |
| A+B/after-check | 40 | 0/40 | 0/40 | 0/40 | 0/40 | - | 139.9 | 21.5 | 123.7 | 175.6 | 20.7 | 0.0 | 3.01 |

### E5 (cost of the fix)

#### Latency per call (ms), DynamoDB Local

| Operation | outcome | calls | mean | p50 | p95 | from configs |
|---|---|---|---|---|---|---|
| set_endpoint | done | 21749 | 1.71 | 1.56 | 3.00 | none/all, none/after-check |
| set_endpoint_if_newer | ok | 27317 | 1.82 | 1.66 | 3.12 | A/after-check, A+B/after-check |
| set_endpoint_if_newer | rejected | 1823 | 1.89 | 1.72 | 3.23 | A/after-check, A+B/after-check |
| set_endpoint_if_newer | all | 29140 | 1.83 | 1.67 | 3.13 | A/after-check, A+B/after-check |
| delete_plan | done | 14989 | 1.74 | 1.58 | 3.01 | none/all, none/after-check, A/after-check |
| delete_plan_if_unused | ok | 4934 | 3.29 | 3.14 | 4.50 | A+B/after-check |

#### Extra latency of the conditional operation (all outcomes)

| Fix | unconditional | conditional | mean diff ms | p50 diff ms | p95 diff ms |
|---|---|---|---|---|---|
| Fix A write | set_endpoint | set_endpoint_if_newer | 0.12 | 0.11 | 0.12 |
| Fix B delete | delete_plan | delete_plan_if_unused | 1.55 | 1.55 | 1.49 |

#### Rejections (Fix A) and skipped deletes (Fix B)

| Config | conditional writes | rejected | rejected % | conditional deletes | skipped | skipped % |
|---|---|---|---|---|---|---|
| A/after-check | 14783 | 996 | 6.7 | 0 | 0 | - |
| A+B/after-check | 14357 | 827 | 5.8 | 4934 | 0 | 0.0 |
