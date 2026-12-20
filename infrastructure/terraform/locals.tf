locals {
  public_subnet_cidrs  = ["10.40.0.0/24", "10.40.1.0/24"]
  private_subnet_cidrs = ["10.40.10.0/24", "10.40.11.0/24"]
  db_subnet_cidrs      = ["10.40.20.0/24", "10.40.21.0/24"]
  s3_endpoint          = "https://s3.${var.aws_region}.amazonaws.com"
}
