# AWS Entity Resolution: Rule-Based Patient Dedup -> Governed S3 Tables

**Industry:** Healthcare Interoperability & Master Patient Index (*Cascade Synthetic Health Network*)  
**Status:** Offline validated (`cfn-lint 1.64.0`, `botocore 1.45.8` `Stubber`, 14-rule WAF Policy-as-Code) · **$0.00 AWS spend**

## Architecture

Uses serverless `AWS::EntityResolution::SchemaMapping` (with `Hashed: true` on email PII) and `AWS::EntityResolution::MatchingWorkflow` (`RULE_MATCHING` + `IncrementalRunConfig: IMMEDIATE`) reading a Glue Data Catalog intake table and writing deduplicated golden Master Patient Index links into an Apache Iceberg S3 Table governed by `AWS::S3Tables::TableBucketPolicy`.

## Quick Commands (`$0.00` Offline)

```bash
python labs/entity-resolution-patient-dedup/scripts/plan.py --run-id ErMpi01
python labs/entity-resolution-patient-dedup/scripts/validate.py --run-id ErMpi01 --offline
```
