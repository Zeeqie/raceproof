### AWS demo cost estimate

Requests measured by the local dry run (`20` runs, same code and configs as the AWS run): **64524**. Real DynamoDB adds network latency to every call, so the AWS run makes fewer requests in the same time: these counts are an upper bound.

| Operation | requests | units each | units | type |
|---|---|---|---|---|
| BatchWriteItem | 64 | 857 items total | 857 | WRU |
| CreateTable | 2 | 0 (control plane) | 0 | - |
| DeleteItem | 1904 | 1 | 1904 | WRU |
| DeleteTable | 2 | 0 (control plane) | 0 | - |
| DescribeTable | 2 | 0 (control plane) | 0 | - |
| GetItem | 48267 | 1 | 48267 | RRU |
| PutItem | 4134 | 1 | 4134 | WRU |
| Scan | 6498 | 3 | 19494 | RRU |
| UpdateItem | 3651 | 1 | 3651 | WRU |

Scan units: at most 135 plans in a run x 64 B = 8640 B, ceil(/4096) = 3 RRU per Scan.

| Item | Value |
|---|---|
| Price per RRU (ap-southeast-1, on-demand Standard) | 0.0000001425 USD |
| Price per WRU | 0.0000007100 USD |
| Price source | AWS Price List API, `https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonDynamoDB/20261210175451/ap-southeast-1/index.json` (publicationDate 2026-12-10T17:54:51Z) |
| Reads | 67761 RRU x 1.425e-07 = 0.009656 USD |
| Writes | 10546 WRU x 7.1e-07 = 0.007488 USD |
| **Total** | **0.017144 USD = 0.0716 MYR** |
| USD->MYR | 4.176 (Bank Negara Malaysia selling rate, read 2026-12-11) |
| Storage | under 1 MB for under an hour; first 25 GB-month is 0 USD in the same price list |

Hard ceiling: the demo stops before exceeding `--max-requests 80000`. Even if every one of those requests were billed as a full 25-item batch write: 80000 x 25 WRU x 7.1e-07 = 1.4200 USD = 5.9299 MYR.
