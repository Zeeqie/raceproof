# AWS demo runbook

One run of the threaded demo against real DynamoDB, then everything is
destroyed. Decisions: DECISIONS.md D14. Expected cost and how it was
derived: [experiments/aws_demo/cost_estimate.md](../experiments/aws_demo/cost_estimate.md).

Every step that creates, changes or deletes something in AWS is marked
**[writes]**. Everything else is read-only.

## 0. Before anything

| Check | How |
|---|---|
| Logged in with short-lived credentials | `aws login` (console session; no access keys on disk) |
| Which account | `aws sts get-caller-identity` |
| Free plan, credits left | `aws freetier get-account-plan-state`, or the Cost and Usage widget on the console home page |
| Budget alert exists | `aws budgets describe-budgets --account-id <id>` |
| Region | `ap-southeast-1` throughout |

If no budget exists, create one in the console (free: budgets with email
alerts cost nothing; only action-enabled budgets beyond two, and budget
reports, are charged): Billing and Cost Management, Budgets, Create budget,
Use a template, **Zero spend budget**, your email. It alerts once spending
goes past the Free Tier limits.

Set for the rest of the session (the account ID is never committed):

```sh
export TF_VAR_region=ap-southeast-1
export TF_VAR_allowed_account_id=<12-digit account id>
```

## 1. Plan (read-only)

```sh
cd terraform
terraform init
terraform validate
terraform plan -out=demo.tfplan
```

Expect: 2 to add (`raceproof-demo-plans`, `raceproof-demo-endpoints`), 0 to
change, 0 to destroy.

## 2. Create the tables [writes]

```sh
terraform apply demo.tfplan
```

## 3. Run the demo [writes: items only]

```sh
cd ..
RACEPROOF_I_APPROVE_AWS=1 RACEPROOF_AWS_ACCOUNT_ID=$TF_VAR_allowed_account_id \
  .venv/bin/python scripts/aws_demo.py --target aws --region ap-southeast-1 \
  --table-prefix raceproof-demo --out-dir experiments/aws_demo/aws
.venv/bin/python scripts/e4_summary.py experiments/aws_demo/aws --out experiments/aws_demo/aws/summary.md
```

The script refuses to start unless the approval variable is set, the active
credentials belong to that account, and both tables are on-demand and tagged
`project=raceproof`. It stops before passing 80,000 requests, and leaves the
tables empty.

## 4. Destroy [writes]

```sh
cd terraform
terraform destroy
```

## 5. Verify nothing is left (read-only)

```sh
aws dynamodb list-tables --region ap-southeast-1 \
  --query "TableNames[?starts_with(@, 'raceproof')]" --output text
# expected: empty output

aws resourcegroupstaggingapi get-resources --region ap-southeast-1 \
  --tag-filters Key=project,Values=raceproof --query "ResourceTagMappingList[].ResourceARN"
# expected: []  (the tagging index can lag a few minutes behind a delete)
```

If `terraform destroy` fails or the state is lost, delete by name (only
these two tables):

```sh
aws dynamodb delete-table --region ap-southeast-1 --table-name raceproof-demo-plans
aws dynamodb delete-table --region ap-southeast-1 --table-name raceproof-demo-endpoints
```

Then rerun step 5. Finally, check the next day's bill in Billing and Cost
Management (charges appear with a delay).
