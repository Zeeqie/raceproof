### E4/E5 environment

| Item | Value |
|---|---|
| date_utc | `2026-12-11T17:19:31Z` |
| os | `macOS-26.5-arm64-arm-64bit` |
| python | `3.12.15` |
| boto3 | `1.44.23` |
| runs_per_config | `10` |
| target | `aws` |
| region | `ap-southeast-1` |
| duration_s | `3.0` |
| max_requests | `80000` |

### E4 (real backend): per config

| Config | runs | broke | broken at end | I2 | runs with unconfirmed samples | first break s (median) | samples/run (mean) | sample gap ms (mean) | plans/run (mean) | passes/run (mean) | rejected writes/run (mean) | skipped deletes/run (mean) | wall s/run (mean) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| none/after-check | 10 | 6/10 | 4/10 | 3/10 | 1/10 | 0.90 | 5.4 | 589.3 | 38.3 | 19.6 | 0.0 | 0.0 | 3.26 |
| A/after-check | 10 | 0/10 | 0/10 | 0/10 | 0/10 | - | 6.0 | 551.2 | 37.9 | 16.9 | 5.9 | 0.0 | 3.35 |

### E5 (cost of the fix)

#### Latency per call (ms), AWS DynamoDB (ap-southeast-1)

| Operation | outcome | calls | mean | p50 | p95 | from configs |
|---|---|---|---|---|---|---|
| set_endpoint | done | 324 | 50.42 | 27.82 | 136.68 | none/after-check |
| set_endpoint_if_newer | ok | 360 | 48.55 | 26.21 | 132.20 | A/after-check |
| set_endpoint_if_newer | rejected | 59 | 68.83 | 65.58 | 140.26 | A/after-check |
| set_endpoint_if_newer | all | 419 | 51.41 | 27.77 | 135.56 | A/after-check |
| delete_plan | done | 667 | 47.05 | 26.13 | 133.42 | none/after-check, A/after-check |

#### Extra latency of the conditional operation (all outcomes)

| Fix | unconditional | conditional | mean diff ms | p50 diff ms | p95 diff ms |
|---|---|---|---|---|---|
| Fix A write | set_endpoint | set_endpoint_if_newer | 0.99 | -0.04 | -1.12 |
| Fix B delete | delete_plan | delete_plan_if_unused | - | - | - |

#### Rejections (Fix A) and skipped deletes (Fix B)

| Config | conditional writes | rejected | rejected % | conditional deletes | skipped | skipped % |
|---|---|---|---|---|---|---|
| A/after-check | 419 | 59 | 14.1 | 0 | 0 | - |
