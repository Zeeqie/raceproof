output "table_prefix" {
  description = "Pass to scripts/aws_demo.py --table-prefix."
  value       = var.table_prefix
}

output "table_names" {
  value = [aws_dynamodb_table.plans.name, aws_dynamodb_table.endpoints.name]
}
