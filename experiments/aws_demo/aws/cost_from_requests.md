### AWS demo: cost from the run's own request counts

Requests counted by the AWS run itself (`20` of `20` runs, stopped early: `None`): **5483**, against **64524** in the local dry run (8.5%). Same unit rules as the estimate. This is a calculation from counted requests, not the AWS bill.

| Operation | requests | units each | units | type |
|---|---|---|---|---|
| BatchWriteItem | 43 | 365 items total | 365 | WRU |
| DeleteItem | 667 | 1 | 667 | WRU |
| DescribeTable | 2 | 0 (control plane) | 0 | - |
| GetItem | 2557 | 1 | 2557 | RRU |
| ListTagsOfResource | 2 | 0 (control plane) | 0 | - |
| PutItem | 1086 | 1 | 1086 | WRU |
| Scan | 707 | 1 | 707 | RRU |
| UpdateItem | 419 | 1 | 419 | WRU |

Scan units: at most 40 plans in a run x 64 B = 2560 B, ceil(/4096) = 1 RRU per Scan.

| Item | Value |
|---|---|
| Price per RRU (ap-southeast-1, on-demand Standard) | 0.0000001425 USD |
| Price per WRU | 0.0000007100 USD |
| Price source | AWS Price List API, `https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonDynamoDB/20261210175451/ap-southeast-1/index.json` (publicationDate 2026-12-10T17:54:51Z) |
| Reads | 3264 RRU x 1.425e-07 = 0.000465 USD |
| Writes | 2537 WRU x 7.1e-07 = 0.001801 USD |
| **Total** | **0.002266 USD = 0.0095 MYR** |
| USD->MYR | 4.176 (Bank Negara Malaysia selling rate, read 2026-12-11) |
| Estimate (local dry run, upper bound) | 0.017144 USD = 0.0716 MYR |
