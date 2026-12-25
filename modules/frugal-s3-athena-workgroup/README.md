# Module: `frugal-s3-athena-workgroup`

Reusable TLS-only, 1-day-expiring S3 results bucket + hard cost-capped Amazon Athena WorkGroup (`BytesScannedCutoffPerQuery`, `EnforceWorkGroupConfiguration: true`).

## What Changes Before Production
- Tune `BytesScannedCutoff` per workload tier, enable SSE-KMS if required, and retain audit/query logs per corporate retention policy.
