# Phase 17.11 AWS architecture

19 December 2026.

This phase prepares a lean private staging architecture. No AWS resource was created. Production readiness remains **NOT READY**.

## 1. Current application shape

The serving design is two processes:

| Process | Role | Current local placement |
| --- | --- | --- |
| API | FastAPI, tenant authentication, upload, job create, export | Compose `api` on the `proxy` network |
| Worker | Claim jobs, read objects, call the provider | Compose `worker` on the `egress` network |

PostgreSQL is the optional shared store. SQLite remains the local demo default. Object bytes for PostgreSQL can live on local disk or an S3-compatible endpoint. The S3 client signs requests with `CONTRACTIQ_S3_ACCESS_KEY` and `CONTRACTIQ_S3_SECRET_KEY`. It does not use the ECS task role.

Required runtime names already exist in `Settings`. This phase does not invent new application configuration names.

## 2. Chosen AWS shape

The smallest practical stack that matches the requirements is ECS Fargate, not Kubernetes.

```
Internet
  -> ALB :443 (ACM)
    -> private API tasks :8000
         -> private RDS PostgreSQL :5432
         -> private S3 objects (gateway endpoint)
Worker tasks (no inbound)
  -> private RDS PostgreSQL :5432
  -> private S3 objects (gateway endpoint)
  -> NAT gateway -> OpenRouter and AWS APIs
```

| Requirement | Service | Why this service |
| --- | --- | --- |
| HTTPS ingress | Application Load Balancer + ACM | Managed TLS, health checks on `/ready` |
| Private API and worker | ECS Fargate | Matches the current two-process design |
| Managed PostgreSQL | RDS PostgreSQL 16 | Private, encrypted, automated backups |
| Private object storage | S3 | Block Public Access, default SSE-KMS, TLS-only policy |
| Managed secrets | Secrets Manager | Task definitions hold ARNs, not values |
| Managed keys | KMS | Separate keys for RDS, S3, secrets, and logs |
| Logs and alarms | CloudWatch + SNS | Off-host logs; alarm topic without a live subscription yet |
| Provider egress | One NAT gateway | Private worker cannot reach OpenRouter without egress |

Rejected for this phase: EKS, extra queues, public task IPs, a public database, and interface endpoints in every AZ. Those raise cost before staging has a restore drill.

## 3. Network

VPC `10.40.0.0/16` across two availability zones:

| Tier | CIDRs | Contents |
| --- | --- | --- |
| Public | `10.40.0.0/24`, `10.40.1.0/24` | ALB, one NAT gateway |
| Private application | `10.40.10.0/24`, `10.40.11.0/24` | API and worker tasks, no public IP |
| Private database | `10.40.20.0/24`, `10.40.21.0/24` | RDS subnet group, no internet route |

S3 gateway endpoint is attached to the private and database route tables. Database subnets have no default route to the internet.

One NAT gateway is the staging egress path. A second NAT is a beta reliability option, not the minimum staging shape.

## 4. Identity split

| Principal | Receives | Must not receive |
| --- | --- | --- |
| API task | App database URL, API S3 keys | `OPENROUTER_API_KEY` |
| Worker task | Worker database URL, worker S3 keys, provider key | Operator database URL |
| Operator | Operator database URL, backup key | Public API exposure |
| RDS master | Managed by RDS in Secrets Manager | Application serving |

Separate API and worker IAM roles exist in Terraform. Until the S3 client can sign with the task role, the running process still needs static S3 keys injected from Secrets Manager. Those keys belong to dedicated IAM users with bucket-scoped policies. Terraform creates the users and does not create access keys.

## 5. What this architecture does not yet prove

- No stack has been applied
- No restore drill has run in AWS
- Scheduled backup still copies local blobs unless an operator uses the coordinated object path
- Legal review is still open
- Customer documents are not permitted

See `docs/PHASE_17_11_INFRASTRUCTURE_DESIGN.md` for the Terraform layout and `docs/PHASE_17_11_DEPLOYMENT_RUNBOOK.md` for the later apply sequence.
