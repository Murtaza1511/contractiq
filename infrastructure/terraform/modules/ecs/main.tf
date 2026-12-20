variable "name_prefix" { type = string }
variable "aws_region" { type = string }
variable "private_subnet_ids" { type = list(string) }
variable "api_security_group_id" { type = string }
variable "worker_security_group_id" { type = string }
variable "api_target_group_arn" { type = string }
variable "container_image" { type = string }
variable "api_execution_role_arn" { type = string }
variable "worker_execution_role_arn" { type = string }
variable "api_task_role_arn" { type = string }
variable "worker_task_role_arn" { type = string }
variable "api_cpu" { type = number }
variable "api_memory" { type = number }
variable "worker_cpu" { type = number }
variable "worker_memory" { type = number }
variable "api_desired_count" { type = number }
variable "worker_desired_count" { type = number }
variable "api_log_group" { type = string }
variable "worker_log_group" { type = string }
variable "objects_bucket" { type = string }
variable "s3_endpoint" { type = string }
variable "s3_sse" { type = string }
variable "s3_kms_key_id" { type = string }
variable "serving_budget_usd" { type = string }
variable "api_database_url_arn" { type = string }
variable "worker_database_url_arn" { type = string }
variable "openrouter_api_key_arn" { type = string }

resource "aws_ecr_repository" "this" {
  name                 = var.name_prefix
  image_tag_mutability = "IMMUTABLE"
  image_scanning_configuration { scan_on_push = true }
  encryption_configuration { encryption_type = "AES256" }
}

resource "aws_ecs_cluster" "this" {
  name = var.name_prefix
  setting {
    name  = "containerInsights"
    value = "disabled"
  }
}

locals {
  common_environment = [
    { name = "CONTRACTIQ_DATA_DIR", value = "/var/lib/contractiq" },
    { name = "CONTRACTIQ_SERVICE_USER", value = "contractiq" },
    { name = "CONTRACTIQ_LOG_LEVEL", value = "INFO" },
    { name = "CONTRACTIQ_DATABASE_BACKEND", value = "postgres" },
    { name = "CONTRACTIQ_OBJECT_STORAGE_BACKEND", value = "s3" },
    { name = "CONTRACTIQ_S3_ENDPOINT", value = var.s3_endpoint },
    { name = "CONTRACTIQ_S3_BUCKET", value = var.objects_bucket },
    { name = "CONTRACTIQ_S3_REGION", value = var.aws_region },
    { name = "CONTRACTIQ_S3_SSE", value = var.s3_sse },
    { name = "CONTRACTIQ_S3_KMS_KEY_ID", value = var.s3_kms_key_id },
    { name = "CONTRACTIQ_REQUIRE_TLS", value = "true" },
    { name = "CONTRACTIQ_BACKUP_ENCRYPT", value = "true" },
    { name = "CONTRACTIQ_SERVING_BUDGET_USD", value = var.serving_budget_usd },
    { name = "CONTRACTIQ_EXPOSE_API_DOCS", value = "false" },
    { name = "HOME", value = "/tmp" }
  ]
}

resource "aws_ecs_task_definition" "api" {
  family                   = "${var.name_prefix}-api"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = var.api_cpu
  memory                   = var.api_memory
  execution_role_arn       = var.api_execution_role_arn
  task_role_arn            = var.api_task_role_arn
  runtime_platform {
    operating_system_family = "LINUX"
    cpu_architecture        = "X86_64"
  }

  volume { name = "tmp" }
  volume { name = "data" }

  container_definitions = jsonencode([
    {
      name         = "api"
      image        = var.container_image
      essential    = true
      user         = "10001:10001"
      command      = ["python", "-m", "uvicorn", "contractiq.api.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
      portMappings = [{ containerPort = 8000, protocol = "tcp" }]
      environment  = local.common_environment
      secrets = [
        { name = "CONTRACTIQ_DATABASE_URL", valueFrom = var.api_database_url_arn }
      ]
      readonlyRootFilesystem = true
      mountPoints = [
        { sourceVolume = "tmp", containerPath = "/tmp" },
        { sourceVolume = "data", containerPath = "/var/lib/contractiq" }
      ]
      logConfiguration = {
        logDriver = "awslogs"
        options = {
          awslogs-group         = var.api_log_group
          awslogs-region        = var.aws_region
          awslogs-stream-prefix = "api"
        }
      }
      healthCheck = {
        command     = ["CMD-SHELL", "python -c \"import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/ready', timeout=2)\""]
        interval    = 15
        timeout     = 5
        retries     = 3
        startPeriod = 20
      }
    }
  ])
}

resource "aws_ecs_task_definition" "worker" {
  family                   = "${var.name_prefix}-worker"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = var.worker_cpu
  memory                   = var.worker_memory
  execution_role_arn       = var.worker_execution_role_arn
  task_role_arn            = var.worker_task_role_arn
  runtime_platform {
    operating_system_family = "LINUX"
    cpu_architecture        = "X86_64"
  }

  volume { name = "tmp" }
  volume { name = "data" }

  container_definitions = jsonencode([
    {
      name        = "worker"
      image       = var.container_image
      essential   = true
      user        = "10001:10001"
      command     = ["python", "-m", "contractiq.api.worker"]
      environment = local.common_environment
      secrets = [
        { name = "CONTRACTIQ_DATABASE_URL", valueFrom = var.worker_database_url_arn },
        { name = "OPENROUTER_API_KEY", valueFrom = var.openrouter_api_key_arn }
      ]
      readonlyRootFilesystem = true
      mountPoints = [
        { sourceVolume = "tmp", containerPath = "/tmp" },
        { sourceVolume = "data", containerPath = "/var/lib/contractiq" }
      ]
      logConfiguration = {
        logDriver = "awslogs"
        options = {
          awslogs-group         = var.worker_log_group
          awslogs-region        = var.aws_region
          awslogs-stream-prefix = "worker"
        }
      }
    }
  ])
}

resource "aws_ecs_service" "api" {
  name            = "${var.name_prefix}-api"
  cluster         = aws_ecs_cluster.this.id
  task_definition = aws_ecs_task_definition.api.arn
  desired_count   = var.api_desired_count
  launch_type     = "FARGATE"

  network_configuration {
    subnets          = var.private_subnet_ids
    security_groups  = [var.api_security_group_id]
    assign_public_ip = false
  }

  load_balancer {
    target_group_arn = var.api_target_group_arn
    container_name   = "api"
    container_port   = 8000
  }

  deployment_minimum_healthy_percent = 100
  deployment_maximum_percent         = 200
}

resource "aws_ecs_service" "worker" {
  name            = "${var.name_prefix}-worker"
  cluster         = aws_ecs_cluster.this.id
  task_definition = aws_ecs_task_definition.worker.arn
  desired_count   = var.worker_desired_count
  launch_type     = "FARGATE"

  network_configuration {
    subnets          = var.private_subnet_ids
    security_groups  = [var.worker_security_group_id]
    assign_public_ip = false
  }
}

output "cluster_name" { value = aws_ecs_cluster.this.name }
output "api_service_name" { value = aws_ecs_service.api.name }
output "worker_service_name" { value = aws_ecs_service.worker.name }
output "ecr_repository_url" { value = aws_ecr_repository.this.repository_url }
