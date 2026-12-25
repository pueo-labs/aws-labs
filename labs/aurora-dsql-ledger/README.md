# Amazon Aurora DSQL: Serverless Active-Active Multi-Tenant Clearing Ledger

**Status: offline validated (`2026-12-24`, zero AWS spend).**

**Industry scenario:** Aurelia Synthetic Clearinghouse (FinTech & Payment Clearing).

## Why Aurora DSQL?

**Amazon Aurora DSQL** (`AWS::DSQL::Cluster`) is a serverless, PostgreSQL-compatible distributed SQL database that provisions in seconds, scales to zero idle compute, uses **IAM-only token auth** (zero static DB passwords or Secrets Manager rotation overhead), and enforces serializable isolation via Optimistic Concurrency Control (OCC).

```mermaid
flowchart LR
  API["Synthetic Settlement Request"] --> FN["Clearing Lambda (IAM Auth + OCC 40001 Retry Loop)"]
  FN -->|"dsql:DbConnectAdmin (short-lived IAM token)"| DSQL["Amazon Aurora DSQL Cluster (Serverless, Zero Idle Compute)"]
  DSQL -->|"SQLSTATE 40001 conflict"| FN
  DSQL -->|"COMMITTED (Double-entry invariant preserved)"| OK["Idempotent Clearing Receipt"]
```

## Positive & Negative Controls

- **Positive control 1 (OCC retry):** Injecting 2 `SQLSTATE 40001` serialization conflicts recovers automatically and commits `TX-9001` cleanly.
- **Positive control 2 (Idempotency):** Replaying `TX-9001` returns `IDEMPOTENT_REPLAY` without double-debiting `BANK-A-SETTLE`.
- **Negative control (Insufficient funds + conservation of money):** `TX-9002` ($99,999.99 overdraft) returns `REJECTED_INSUFFICIENT_FUNDS`, and total clearinghouse balance remains strictly invariant (`750000` cents before and after).

## Price card (estimate, unmeasured on invoice)

List prices reviewed **2026-12-24** before any free tier or credits.

| Scope | Estimate (USD) | Notes |
| --- | --- | --- |
| Single bounded run | ~0.012 | Aurora DSQL Distributed Processing Units (~$0.01) + Lambda/Logs (~$0.002) |
| Idle day | ~0.00 | Aurora DSQL scales compute to zero when idle; tiny test storage |
| Persistent charges if not destroyed | ~0.001/day | Minimal DSQL storage ($0.33/GB-month) until destroyed |

## Lifecycle commands

```bash
# Dry-run plan + template SHA-256 digest + dated price card ($0 AWS spend)
python labs/aurora-dsql-ledger/scripts/plan.py --run-id Demo01

# Offline validation with positive + negative controls ($0 AWS spend)
python labs/aurora-dsql-ledger/scripts/validate.py --run-id Demo01 --offline

# Live sandbox deploy (explicit approval + 12-digit allowlist required)
python labs/aurora-dsql-ledger/scripts/deploy.py --run-id Demo01 --sandbox-confirm yes-sandbox --allowed-account-id <12-digit-account-id> --region us-west-2

# Live validation against deployed AWS resources
python labs/aurora-dsql-ledger/scripts/validate.py --run-id Demo01 --region us-west-2 --redact

# Verified teardown (unknown or skipped checks never report clean)
python labs/aurora-dsql-ledger/scripts/destroy.py --run-id Demo01 --region us-west-2 --redact
```

## Local checks & interactive preview

- Unit + `cfn-lint --parameters` suite: `pytest labs/aurora-dsql-ledger/tests/test_lab.py -v`
- AWS SDK wire-contract (`botocore.stub.Stubber` + `moto`): `pytest tests/test_aws_sdk_wire_contracts.py -v`
- Offline interactive simulator: open [catalog/workbench.html](../../catalog/workbench.html?lab=aurora-dsql-ledger) (or run `make serve-catalog`)

## Sources reviewed 2026-12-24

- https://docs.aws.amazon.com/aurora-dsql/latest/userguide/what-is-aurora-dsql.html
- https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-dsql-cluster.html
- https://aws.amazon.com/rds/aurora/dsql/pricing/
