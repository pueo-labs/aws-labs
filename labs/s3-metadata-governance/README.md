# Amazon S3 Metadata V2 & Athena: Live Journal PII Compliance Governance

- **Industry:** Cybersecurity & Financial Data Governance (`Sentinel Synthetic Financial Vault`)
- **Latest AWS Services:** Amazon S3 Metadata V2 (`MetadataConfiguration` with AWS-managed `JournalTableConfiguration` and `InventoryTableConfiguration`), Amazon Athena WorkGroup (`BytesScannedCutoffPerQuery = 100 MB`), AWS Lambda.
- **Evidence Tier:** `offline_validated` (cfn-lint + 12-rule Policy-as-Code + botocore Stubber wire contracts + zero-spend local engine).

## Architecture & Enforcement Boundary

1. **Live S3 Metadata V2 Tables:** `VaultDataBucket` enables V2 `MetadataConfiguration` (`Destination.TableBucketType: aws`) with a 7-day expiring Apache Iceberg Journal Table (`RecordExpiration: ENABLED, Days: 7`) and Live Inventory Table (`ConfigurationState: ENABLED`).
2. **Real-Time Compliance Audit:** `src/metadata_auditor.py` queries the S3 Metadata V2 configuration (`s3:GetBucketMetadataConfiguration`) and runs time-partitioned Athena SQL (`athena:StartQueryExecution`) to detect restricted PII objects missing KMS encryption or mandatory `retention_class` tags.
3. **FinOps Guardrail:** `ComplianceAthenaWorkGroup` enforces `BytesScannedCutoffPerQuery: 104857600` (100 MB) so accidental unpartitioned full-table scans cancel before incurring high query cost.

## Zero-Spend Offline Commands

```bash
python labs/s3-metadata-governance/scripts/plan.py --run-id Demo01
python labs/s3-metadata-governance/scripts/validate.py --run-id Demo01 --offline
pytest labs/s3-metadata-governance/tests/test_lab.py -v
```
