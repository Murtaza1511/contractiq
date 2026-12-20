variable "name_prefix" { type = string }
variable "kms_key_arn" { type = string }

# Secret shells only. Values are written out of band so they never enter Terraform state.
# S3 access uses the ECS task role. Static S3 key secrets are not created.
locals {
  names = {
    api_database_url      = "${var.name_prefix}/api-database-url"
    worker_database_url   = "${var.name_prefix}/worker-database-url"
    operator_database_url = "${var.name_prefix}/operator-database-url"
    openrouter_api_key    = "${var.name_prefix}/openrouter-api-key"
    backup_key            = "${var.name_prefix}/backup-key"
  }
}

resource "aws_secretsmanager_secret" "this" {
  for_each   = local.names
  name       = each.value
  kms_key_id = var.kms_key_arn
}

output "api_database_url_arn" { value = aws_secretsmanager_secret.this["api_database_url"].arn }
output "worker_database_url_arn" { value = aws_secretsmanager_secret.this["worker_database_url"].arn }
output "openrouter_api_key_arn" { value = aws_secretsmanager_secret.this["openrouter_api_key"].arn }

output "api_secret_arns" {
  value = [
    aws_secretsmanager_secret.this["api_database_url"].arn,
  ]
}

output "worker_secret_arns" {
  value = [
    aws_secretsmanager_secret.this["worker_database_url"].arn,
    aws_secretsmanager_secret.this["openrouter_api_key"].arn,
  ]
}
