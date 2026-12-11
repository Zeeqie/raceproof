# Two DynamoDB tables matching src/raceproof/dynamodb.py (DynamoDBStore):
#   <prefix>-plans      hash key generation (N)
#   <prefix>-endpoints  hash key endpoint (S)
# On-demand billing (pay per request, nothing when idle), no deletion
# protection and no point-in-time recovery, so `terraform destroy` removes
# everything and nothing keeps costing afterwards.

provider "aws" {
  region = var.region

  # Refuse to run against any other account, whatever credentials are active.
  allowed_account_ids = [var.allowed_account_id]

  default_tags {
    tags = {
      project = "raceproof"
      ttl     = "demo"
    }
  }
}

resource "aws_dynamodb_table" "plans" {
  name                        = "${var.table_prefix}-plans"
  billing_mode                = "PAY_PER_REQUEST"
  hash_key                    = "generation"
  deletion_protection_enabled = false

  attribute {
    name = "generation"
    type = "N"
  }

  point_in_time_recovery {
    enabled = false
  }
}

resource "aws_dynamodb_table" "endpoints" {
  name                        = "${var.table_prefix}-endpoints"
  billing_mode                = "PAY_PER_REQUEST"
  hash_key                    = "endpoint"
  deletion_protection_enabled = false

  attribute {
    name = "endpoint"
    type = "S"
  }

  point_in_time_recovery {
    enabled = false
  }
}
