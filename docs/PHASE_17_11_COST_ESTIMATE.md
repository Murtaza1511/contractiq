# Phase 17.11 cost estimate

19 December 2026.

These figures are us-east-1 on-demand list prices gathered from official AWS pricing pages and the AWS Price List on 19 December 2026. They are not a quote. Tax, support, model spend, and Free Tier credits are excluded. Confirm in the AWS Pricing Calculator before any purchase.

Hours per month used below: 730.

## 1. Unit prices used

| Item | Source | List price |
| --- | --- | --- |
| Fargate Linux x86 vCPU | [AWS Fargate pricing](https://aws.amazon.com/fargate/pricing/) | $0.000011244 per vCPU-second, about $0.04048 per vCPU-hour |
| Fargate Linux x86 memory | Same page | $0.000001235 per GB-second, about $0.004446 per GB-hour |
| RDS PostgreSQL `db.t4g.micro` Single-AZ | [RDS Price List us-east-1](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonRDS/current/us-east-1/index.csv), publication 2026-12-18 | $0.016 per hour |
| RDS PostgreSQL `db.t4g.micro` Multi-AZ | Same Price List | $0.032 per hour |
| RDS gp3 Single-AZ | Same Price List | $0.115 per GB-month |
| RDS gp3 Multi-AZ | Same Price List | $0.23 per GB-month |
| RDS backup storage above the free allocation | Same Price List | $0.095 per GB-month |
| ALB | [ELB Price List us-east-1](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AWSELB/current/us-east-1/index.csv), publication 2026-12-10 | $0.0225 per hour plus $0.008 per LCU-hour |
| NAT gateway | [VPC pricing](https://aws.amazon.com/vpc/pricing/) | $0.045 per hour plus $0.045 per GB processed |
| Public IPv4 | Same VPC page | $0.005 per address-hour |
| S3 Standard | [S3 Price List us-east-1](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonS3/current/us-east-1/index.csv), publication 2026-12-14 | $0.023 per GB-month for the first 50 TB |
| S3 PUT | Same Price List | $0.005 per 1,000 requests |
| S3 GET | Same Price List | $0.0004 per 1,000 requests |
| KMS customer managed key | [KMS pricing](https://aws.amazon.com/kms/pricing/) | $1 per key-month; $0.03 per 10,000 requests after 20,000 free |
| Secrets Manager | [Secrets Manager pricing](https://aws.amazon.com/secrets-manager/pricing/) | $0.40 per secret-month; $0.05 per 10,000 API calls |
| CloudWatch Logs ingest | [CloudWatch Price List us-east-1](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonCloudWatch/current/us-east-1/index.csv), publication 2026-12-17 | $0.50 per GB |
| CloudWatch Logs storage | Same Price List | $0.03 per GB-month |
| CloudWatch standard alarm | [CloudWatch pricing](https://aws.amazon.com/cloudwatch/pricing/) | $0.10 per alarm-month |

S3 gateway endpoints have no hourly charge.

## 2. Minimum staging

Assumptions:

- One API task and one worker task, each 0.5 vCPU / 1 GB, always on
- RDS `db.t4g.micro` Single-AZ, 20 GB gp3, 7-day backups inside the free backup allocation
- One ALB, about 1 LCU average
- One NAT gateway, 10 GB processed
- Two ALB public IPv4 addresses and one NAT Elastic IP
- 10 GB objects and 20 GB backups in S3
- Four customer managed KMS keys
- Ten Secrets Manager secrets, including the RDS-managed master secret
- 2 GB CloudWatch Logs ingested and stored
- Six standard alarms
- 5 GB internet data transfer out at $0.09 per GB

| Item | Monthly estimate |
| --- | --- |
| Fargate API | $18.02 |
| Fargate worker | $18.02 |
| RDS instance | $11.68 |
| RDS gp3 20 GB | $2.30 |
| RDS backup storage | $0.00 if within allocated storage |
| ALB hours | $16.43 |
| ALB LCU | $5.84 |
| NAT hours | $32.85 |
| NAT processing | $0.45 |
| Public IPv4 | $10.95 |
| S3 storage 30 GB | $0.69 |
| S3 requests | under $0.10 at staging volume |
| KMS keys | $4.00 |
| Secrets Manager | $4.00 |
| CloudWatch Logs | $1.06 |
| CloudWatch alarms | $0.60 |
| Data transfer out | $0.45 |
| **Staging total** | **about $127** |

The earlier roadmap range of $70 to $120 omitted public IPv4 and used a lower completeness bar. NAT, ALB, and IPv4 dominate idle staging cost.

## 3. Small-beta comparison

Assumptions:

- Two API tasks and two worker tasks at 0.5 vCPU / 1 GB
- RDS `db.t4g.micro` Multi-AZ, 50 GB gp3
- One ALB, about 2 LCU
- Two NAT gateways for AZ independence
- Four public IPv4 addresses
- 100 GB objects and 50 GB backups
- Same four KMS keys and ten secrets
- 10 GB logs and eight alarms
- 20 GB internet data transfer out

| Item | Monthly estimate |
| --- | --- |
| Fargate four tasks | $72.08 |
| RDS Multi-AZ instance | $23.36 |
| RDS Multi-AZ gp3 50 GB | $11.50 |
| ALB hours and LCU | $28.11 |
| Two NAT gateways hours | $65.70 |
| NAT processing 40 GB | $1.80 |
| Public IPv4 | $14.60 |
| S3 storage 150 GB | $3.45 |
| KMS, secrets, logs, alarms | about $12 |
| Data transfer out | $1.80 |
| **Small-beta total** | **about $235** |

If beta keeps one NAT gateway, subtract about $33 plus one IPv4 address.

## 4. Workload-dependent costs

These move with actual use and are not locked by the Terraform defaults:

- Fargate hours if tasks scale or use more CPU or memory
- ALB LCU from request rate, connections, and bytes
- NAT processing and internet egress from provider calls and image pulls
- S3 storage from retained PDFs and backups
- CloudWatch ingest from log volume
- RDS CPU credits on `t4g` if CPU stays above baseline: $0.075 per vCPU-hour
- OpenRouter model spend, which can exceed infrastructure cost
- ECR storage, about $0.10 per GB-month

## 5. Cost controls

- Keep one NAT in staging
- Keep tasks at 0.5 vCPU / 1 GB until measured
- Use the S3 gateway endpoint
- Do not leave an idle beta-sized stack running
- Stop or destroy staging when it is unused, after an approved destroy procedure
