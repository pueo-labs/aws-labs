# Bedrock Knowledge Base on S3 Vectors + Enforced Guardrail

**Industry:** Legal & Regulatory Compliance Intelligence (*Lexicon Synthetic Counsel*)  
**Status:** Offline validated (`cfn-lint 1.64.0`, `botocore 1.45.8` `Stubber`, 14-rule WAF Policy-as-Code) · **$0.00 AWS spend**

## Architecture

Eliminates OpenSearch Serverless (`~$350.40/mo` 2-OCU floor) by backing a managed `AWS::Bedrock::KnowledgeBase` directly with `StorageConfiguration.Type: S3_VECTORS`, paired with `AWS::Bedrock::DataSource` (`DataDeletionPolicy: DELETE` for clean teardown) and `AWS::Bedrock::EnforcedGuardrailConfiguration` to enforce prompt-attack blocking across model invocations.

## Quick Commands (`$0.00` Offline)

```bash
python labs/bedrock-kb-s3vectors/scripts/plan.py --run-id KbVec01
python labs/bedrock-kb-s3vectors/scripts/validate.py --run-id KbVec01 --offline
```
