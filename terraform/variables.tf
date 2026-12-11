variable "region" {
  description = "AWS region for the demo tables. No default: must be chosen explicitly."
  type        = string
}

variable "allowed_account_id" {
  description = "The only AWS account this config may touch (12 digits). Pass via TF_VAR_allowed_account_id; never committed."
  type        = string

  validation {
    condition     = can(regex("^[0-9]{12}$", var.allowed_account_id))
    error_message = "allowed_account_id must be a 12-digit AWS account ID."
  }
}

variable "table_prefix" {
  description = "Prefix shared with DynamoDBStore(table_prefix=...): tables are <prefix>-plans and <prefix>-endpoints."
  type        = string
  default     = "raceproof-demo"
}
