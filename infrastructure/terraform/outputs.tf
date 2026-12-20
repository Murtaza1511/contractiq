output "alb_dns_name" {
  value       = module.ingress.alb_dns_name
  description = "Public HTTPS ingress DNS name. Point staging DNS here after apply."
}

output "objects_bucket" {
  value = module.storage.objects_bucket_id
}

output "backups_bucket" {
  value = module.storage.backups_bucket_id
}

output "rds_endpoint" {
  value     = module.database.db_endpoint
  sensitive = true
}

output "ecr_repository_url" {
  value = module.ecs.ecr_repository_url
}

output "api_secret_arns" {
  value = module.secrets.api_secret_arns
}

output "worker_secret_arns" {
  value = module.secrets.worker_secret_arns
}

output "alarm_topic_arn" {
  value = module.monitoring.alarm_topic_arn
}
