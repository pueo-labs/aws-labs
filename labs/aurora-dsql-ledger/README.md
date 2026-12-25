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
