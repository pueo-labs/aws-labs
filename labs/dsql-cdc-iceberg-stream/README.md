# Aurora DSQL CDC Streams -> Kinesis ON_DEMAND -> S3 Tables PutRows

**Industry:** Capital Markets Trade Surveillance & Real-Time Risk (*Vesper Synthetic Exchange*)  
**Status:** Offline validated (`cfn-lint 1.64.0`, `botocore 1.45.8` `Stubber`, 14-rule WAF Policy-as-Code) · **$0.00 AWS spend**

## Architecture

Streams live Aurora DSQL transactions via `AWS::DSQL::Stream` (JSON CDC) into an encrypted `ON_DEMAND` Kinesis Data Stream consumed by a Lambda `EventSourceMapping` that detects self-dealing wash trades, quarantines corrupt envelopes, and writes compliant records directly into an Apache Iceberg table (`s3tables:PutRows`) governed by `AWS::S3Tables::TableBucketPolicy` and `AWS::S3Tables::TablePolicy`.

> Destroy immediately after any live sandbox run so the `ON_DEMAND` Kinesis stream incurs `$0.00` idle cost.

## Quick Commands (`$0.00` Offline)

```bash
python labs/dsql-cdc-iceberg-stream/scripts/plan.py --run-id DsqlCdc01
python labs/dsql-cdc-iceberg-stream/scripts/validate.py --run-id DsqlCdc01 --offline
```
