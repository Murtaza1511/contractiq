provider "aws" {
  region = var.aws_region

  default_tags {
    tags = {
      Project     = "contractiq"
      Environment = var.environment
      ManagedBy   = "terraform"
      Phase       = "17.12"
    }
  }
}
