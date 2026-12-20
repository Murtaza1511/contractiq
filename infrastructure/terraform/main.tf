module "kms" {
  source      = "./modules/kms"
  name_prefix = var.name_prefix
}

module "network" {
  source               = "./modules/network"
  name_prefix          = var.name_prefix
  vpc_cidr             = var.vpc_cidr
  availability_zones   = var.availability_zones
  public_subnet_cidrs  = local.public_subnet_cidrs
  private_subnet_cidrs = local.private_subnet_cidrs
  db_subnet_cidrs      = local.db_subnet_cidrs
  aws_region           = var.aws_region
}

module "security_groups" {
  source      = "./modules/security_groups"
  name_prefix = var.name_prefix
  vpc_id      = module.network.vpc_id
}

module "storage" {
  source           = "./modules/storage"
  name_prefix      = var.name_prefix
  kms_key_arn      = module.kms.s3_key_arn
  logs_kms_key_arn = module.kms.logs_key_arn
}

module "secrets" {
  source      = "./modules/secrets"
  name_prefix = var.name_prefix
  kms_key_arn = module.kms.secrets_key_arn
}

module "database" {
  source                = "./modules/database"
  name_prefix           = var.name_prefix
  subnet_ids            = module.network.db_subnet_ids
  security_group_id     = module.security_groups.rds_security_group_id
  kms_key_arn           = module.kms.rds_key_arn
  instance_class        = var.db_instance_class
  allocated_storage_gb  = var.db_allocated_storage_gb
  multi_az              = var.db_multi_az
  backup_retention_days = var.db_backup_retention_days
  logs_kms_key_arn      = module.kms.logs_key_arn
  log_retention_days    = var.log_retention_days
}

module "ingress" {
  source                = "./modules/ingress"
  name_prefix           = var.name_prefix
  vpc_id                = module.network.vpc_id
  public_subnet_ids     = module.network.public_subnet_ids
  alb_security_group_id = module.security_groups.alb_security_group_id
  certificate_arn       = var.acm_certificate_arn
}

module "iam" {
  source              = "./modules/iam"
  name_prefix         = var.name_prefix
  aws_region          = var.aws_region
  objects_bucket_arn  = module.storage.objects_bucket_arn
  backups_bucket_arn  = module.storage.backups_bucket_arn
  s3_kms_key_arn      = module.kms.s3_key_arn
  secrets_kms_key_arn = module.kms.secrets_key_arn
  api_secret_arns     = module.secrets.api_secret_arns
  worker_secret_arns  = module.secrets.worker_secret_arns
}

module "ecs" {
  source                    = "./modules/ecs"
  name_prefix               = var.name_prefix
  aws_region                = var.aws_region
  private_subnet_ids        = module.network.private_subnet_ids
  api_security_group_id     = module.security_groups.api_security_group_id
  worker_security_group_id  = module.security_groups.worker_security_group_id
  api_target_group_arn      = module.ingress.api_target_group_arn
  container_image           = var.container_image
  api_execution_role_arn    = module.iam.api_execution_role_arn
  worker_execution_role_arn = module.iam.worker_execution_role_arn
  api_task_role_arn         = module.iam.api_task_role_arn
  worker_task_role_arn      = module.iam.worker_task_role_arn
  api_cpu                   = var.api_cpu
  api_memory                = var.api_memory
  worker_cpu                = var.worker_cpu
  worker_memory             = var.worker_memory
  api_desired_count         = var.api_desired_count
  worker_desired_count      = var.worker_desired_count
  api_log_group             = module.monitoring.api_log_group
  worker_log_group          = module.monitoring.worker_log_group
  objects_bucket            = module.storage.objects_bucket_id
  s3_endpoint               = local.s3_endpoint
  s3_sse                    = var.s3_sse
  s3_kms_key_id             = module.kms.s3_key_arn
  serving_budget_usd        = var.serving_budget_usd
  api_database_url_arn      = module.secrets.api_database_url_arn
  worker_database_url_arn   = module.secrets.worker_database_url_arn
  openrouter_api_key_arn    = module.secrets.openrouter_api_key_arn
}

module "monitoring" {
  source                  = "./modules/monitoring"
  name_prefix             = var.name_prefix
  logs_kms_key_arn        = module.kms.logs_key_arn
  log_retention_days      = var.log_retention_days
  alb_arn_suffix          = module.ingress.alb_arn_suffix
  target_group_arn_suffix = module.ingress.target_group_arn_suffix
  db_instance_id          = module.database.db_instance_id
}
