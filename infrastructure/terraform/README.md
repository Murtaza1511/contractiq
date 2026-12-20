# ContractIQ private staging Terraform

This directory defines a lean AWS staging stack. Phase 17.11 prepares the definitions only.

Do not run `terraform apply` from this phase. Do not put secret values in `tfvars` or task definitions.

```
terraform fmt -recursive
terraform init -backend=false
terraform validate
```

`terraform plan` requires AWS credentials and is out of scope until an approved provisioning window.

Secret values are written to Secrets Manager after apply, using the runbook in `docs/PHASE_17_11_DEPLOYMENT_RUNBOOK.md`.
