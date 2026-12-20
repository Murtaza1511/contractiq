variable "name_prefix" { type = string }
variable "aws_region" { type = string }
variable "objects_bucket_arn" { type = string }
variable "backups_bucket_arn" { type = string }
variable "s3_kms_key_arn" { type = string }
variable "secrets_kms_key_arn" { type = string }
variable "api_secret_arns" { type = list(string) }
variable "worker_secret_arns" { type = list(string) }

data "aws_iam_policy_document" "ecs_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ecs-tasks.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "api_execution" {
  name               = "${var.name_prefix}-api-execution"
  assume_role_policy = data.aws_iam_policy_document.ecs_assume.json
}

resource "aws_iam_role" "worker_execution" {
  name               = "${var.name_prefix}-worker-execution"
  assume_role_policy = data.aws_iam_policy_document.ecs_assume.json
}

resource "aws_iam_role_policy_attachment" "api_execution_managed" {
  role       = aws_iam_role.api_execution.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

resource "aws_iam_role_policy_attachment" "worker_execution_managed" {
  role       = aws_iam_role.worker_execution.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

resource "aws_iam_role_policy" "api_execution_secrets" {
  name = "${var.name_prefix}-api-execution-secrets"
  role = aws_iam_role.api_execution.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["secretsmanager:GetSecretValue"]
        Resource = var.api_secret_arns
      },
      {
        Effect   = "Allow"
        Action   = ["kms:Decrypt"]
        Resource = [var.secrets_kms_key_arn]
      }
    ]
  })
}

resource "aws_iam_role_policy" "worker_execution_secrets" {
  name = "${var.name_prefix}-worker-execution-secrets"
  role = aws_iam_role.worker_execution.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["secretsmanager:GetSecretValue"]
        Resource = var.worker_secret_arns
      },
      {
        Effect   = "Allow"
        Action   = ["kms:Decrypt"]
        Resource = [var.secrets_kms_key_arn]
      }
    ]
  })
}

resource "aws_iam_role" "api_task" {
  name               = "${var.name_prefix}-api-task"
  assume_role_policy = data.aws_iam_policy_document.ecs_assume.json
}

resource "aws_iam_role" "worker_task" {
  name               = "${var.name_prefix}-worker-task"
  assume_role_policy = data.aws_iam_policy_document.ecs_assume.json
}

locals {
  object_actions = [
    "s3:GetObject",
    "s3:PutObject",
    "s3:PutObjectAcl",
    "s3:DeleteObject",
    "s3:AbortMultipartUpload"
  ]
  kms_object_actions = [
    "kms:Decrypt",
    "kms:Encrypt",
    "kms:GenerateDataKey",
    "kms:DescribeKey"
  ]
}

resource "aws_iam_role_policy" "api_objects" {
  name = "${var.name_prefix}-api-objects"
  role = aws_iam_role.api_task.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "ListObjectsBucket"
        Effect   = "Allow"
        Action   = ["s3:ListBucket"]
        Resource = [var.objects_bucket_arn]
      },
      {
        Sid      = "OrganizationObjects"
        Effect   = "Allow"
        Action   = local.object_actions
        Resource = ["${var.objects_bucket_arn}/org/*"]
      },
      {
        Sid      = "ObjectEncryptionKey"
        Effect   = "Allow"
        Action   = local.kms_object_actions
        Resource = [var.s3_kms_key_arn]
        Condition = {
          StringEquals = {
            "kms:ViaService" = "s3.${var.aws_region}.amazonaws.com"
          }
        }
      }
    ]
  })
}

resource "aws_iam_role_policy" "worker_objects" {
  name = "${var.name_prefix}-worker-objects"
  role = aws_iam_role.worker_task.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "ListObjectsBucket"
        Effect   = "Allow"
        Action   = ["s3:ListBucket"]
        Resource = [var.objects_bucket_arn]
      },
      {
        Sid      = "OrganizationObjects"
        Effect   = "Allow"
        Action   = local.object_actions
        Resource = ["${var.objects_bucket_arn}/org/*"]
      },
      {
        Sid      = "ObjectEncryptionKey"
        Effect   = "Allow"
        Action   = local.kms_object_actions
        Resource = [var.s3_kms_key_arn]
        Condition = {
          StringEquals = {
            "kms:ViaService" = "s3.${var.aws_region}.amazonaws.com"
          }
        }
      }
    ]
  })
}

output "api_execution_role_arn" { value = aws_iam_role.api_execution.arn }
output "worker_execution_role_arn" { value = aws_iam_role.worker_execution.arn }
output "api_task_role_arn" { value = aws_iam_role.api_task.arn }
output "worker_task_role_arn" { value = aws_iam_role.worker_task.arn }
