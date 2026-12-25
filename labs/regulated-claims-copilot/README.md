# Composed Pilot Blueprint: Governed Claims Adjudication Copilot

- **Industry:** Regulated Insurance & Healthcare Adjudication (`Vanguard Synthetic Mutual`)
- **Composed AWS Services (5 Flagship Planes):**
  1. **Policy Knowledge Plane:** `AWS::S3Vectors::VectorBucket` + `Index` (cosine `float32`, non-filterable `clause_text`) + TLS-only `VectorBucketPolicy`
  2. **Formal Verification Plane:** `AWS::Bedrock::AutomatedReasoningPolicy` + `Guardrail` (refutes hallucinated coverage claims before payout)
  3. **Agentic Control Plane:** `AWS::BedrockAgentCore::Runtime` (Python 3.13) + `Gateway` + `PolicyEngine` + Cedar `Policy` (`ENFORCE`: `$1 <= payout <= $5,000`, `reasoning_finding == "VALID"`, `jurisdiction == "approved"`)
  4. **Durable Settlement Ledger:** `AWS::DSQL::Cluster` (IAM SigV4 only, `DeletionProtectionEnabled: false`) + `AWS::Lambda::Function` (`DurableConfig` checkpoint-and-replay, JSON logging, X-Ray PassThrough)
  5. **Immutable Audit Lakehouse:** `AWS::S3Tables::TableBucket` + `Namespace` + `Table` (`ICEBERG`) receiving every decision via `s3tables:PutRows`
- **Evidence Tier:** `offline_validated` (`$0.00` idle cost, `~$0.0385` estimated single run, 14/14 WAF Policy-as-Code rules clean).

## Positive & Negative Controls

- **Positive Control (`CLM-2026-001`):** `$1,850` covered peril in `approved` jurisdiction, Automated Reasoning `VALID`, Cedar `ALLOW` -> Aurora DSQL settlement committed + 1 Iceberg audit row via `s3tables:PutRows`.
- **Negative Control 1 (`CLM-2026-002` - Hallucination):** Unendorsed flood claim -> Automated Reasoning `INVALID` -> payout blocked before DSQL write, refusal audited to S3 Tables.
- **Negative Control 2 (`CLM-2026-003` - Authority Escalation):** `$12,000` claim above `$5,000` cap -> Cedar `FORBID` (`-32002`) -> Durable workflow pauses for human signoff at `$0.00` idle compute.
- **Negative Control 3 (`CLM-2026-004` - Isolation):** S3 Vectors blocks retired clauses and rejects filtering on non-filterable `clause_text`.

## Zero-Spend Offline Commands

```bash
python labs/regulated-claims-copilot/scripts/plan.py --run-id Pilot01
python labs/regulated-claims-copilot/scripts/validate.py --run-id Pilot01 --offline
pytest labs/regulated-claims-copilot/tests/test_lab.py -v
```
