variable "aws_region" {
  type        = string
  description = "AWS region for the private staging stack."
  default     = "us-east-1"
}

variable "environment" {
  type        = string
  description = "Environment name. Staging only in this phase."
  default     = "staging"
}

variable "name_prefix" {
  type        = string
  description = "Prefix for resource names."
  default     = "contractiq-staging"
}

variable "vpc_cidr" {
  type        = string
  description = "VPC CIDR."
  default     = "10.40.0.0/16"
}

variable "availability_zones" {
  type        = list(string)
  description = "Two AZs. ALB requires two public subnets."
  default     = ["us-east-1a", "us-east-1b"]
}

variable "acm_certificate_arn" {
  type        = string
  description = "ACM certificate ARN for HTTPS. Created outside this stack after DNS exists."
}

variable "container_image" {
  type        = string
  description = "API and worker image URI. Do not put secrets in the image."
}

variable "api_cpu" {
  type    = number
  default = 512
}

variable "api_memory" {
  type    = number
  default = 1024
}

variable "worker_cpu" {
  type    = number
  default = 512
}

variable "worker_memory" {
  type    = number
  default = 1024
}

variable "api_desired_count" {
  type    = number
  default = 1
}

variable "worker_desired_count" {
  type    = number
  default = 1
}

variable "db_instance_class" {
  type    = string
  default = "db.t4g.micro"
}

variable "db_allocated_storage_gb" {
  type    = number
  default = 20
}

variable "db_multi_az" {
  type        = bool
  description = "False for minimum staging. True for a more reliable small-beta shape."
  default     = false
}

variable "db_backup_retention_days" {
  type    = number
  default = 7
}

variable "log_retention_days" {
  type    = number
  default = 14
}

variable "serving_budget_usd" {
  type        = string
  description = "Non-secret serving cap injected as CONTRACTIQ_SERVING_BUDGET_USD."
  default     = "1"
}

variable "s3_sse" {
  type        = string
  description = "CONTRACTIQ_S3_SSE value. Staging uses aws:kms."
  default     = "aws:kms"
}
