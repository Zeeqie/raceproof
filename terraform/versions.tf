terraform {
  # Exact pins: this config is applied once for a demo and destroyed; a
  # newer CLI or provider should be a deliberate change (D14).
  required_version = "= 1.16.1"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "= 6.75.0"
    }
  }

  # Local state on purpose (D14): one person, one short-lived demo, then
  # destroy. The state file is gitignored.
}
