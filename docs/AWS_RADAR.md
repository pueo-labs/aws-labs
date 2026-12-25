# AWS Data & AI Radar (`2026-12-25`)

Generated from the live public AWS What's New RSS feed (`https://aws.amazon.com/about-aws/whats-new/recent/feed/`, zero AWS credentials) cross-checked against bundled `cfn-lint 1.64.0` CloudFormation schemas and `botocore 1.45.8` wire-level API models.

Re-run at any time with `$0.00` AWS spend (or automated weekly via `.github/workflows/aws-radar.yml`):
```bash
python tools/aws_research.py whats-new --topic data-ai --limit 25
python tools/aws_research.py radar-diff
python tools/aws_research.py price-drift --live-index
```

## Recent AWS Data & AI Launches Reviewed (Dec 2026)

| Date | Announcement | Mapped Lab / Status | CFN Schema & Boto3 Wire Status |
| --- | --- | --- | --- |
| 2026-12-23 | Claude Fable 5.2 & Mythos 5.2 on Bedrock (EU cross-Region inference) | `bedrock-intelligent-routing` (inference profile pattern) | `AWS::Bedrock::ApplicationInferenceProfile` + `bedrock-runtime:Converse` verified |
| 2026-12-22 | Amazon S3 Tables direct streaming row ingestion (`PutRows`) in 9 additional Regions | `strands-agentcore-lakehouse`, `regulated-claims-copilot`, `s3-tables-lakehouse` | `AWS::S3Tables::TableBucket/Namespace/Table` + `s3tables:PutRows` verified |
| 2026-12-21 | Claude Sonnet 5.6 & Opus 5.6 on Amazon Bedrock | `bedrock-intelligent-routing` / `agentcore*` | `bedrock-runtime:Converse` verified |
| 2026-12-18 | Amazon Aurora DSQL three-active multi-Region cluster peering & PostgreSQL triggers | `aurora-dsql-ledger` | `AWS::DSQL::Cluster` + `dsql` (16 ops, IAM token auth) verified |
| 2026-12-18 | AWS Lambda Durable Functions bulk execution stop | `lambda-durable-agent` | `AWS::Lambda::Function.DurableConfig` + `lambda:ListDurableExecutionsByFunction/GetDurableExecution/StopDurableExecution` verified |
| 2026-12-18 | AWS Clean Rooms larger PySpark workers (up to 32 vCPU) | `clean-rooms-privacy-analytics` | `AWS::CleanRooms::Collaboration/Membership/ConfiguredTable/PrivacyBudgetTemplate` + `cleanrooms` (103 ops) verified |
| 2026-12-17 | Apache Iceberg materialized views on AWS (up to 9x faster lakehouse SQL) | `s3-tables-lakehouse` (follow-on candidate) | `AWS::S3Tables::Table` + `athena:StartQueryExecution` verified |
| 2026-12-16 | Amazon Aurora DSQL savepoints | `aurora-dsql-ledger` | `dsql:GetCluster` + OCC 40001 retry verified |
| 2026-12 | Amazon S3 Vectors native float32 cosine vector buckets & indexes | `s3-vectors-rag` | `AWS::S3Vectors::VectorBucket/Index/VectorBucketPolicy` + `s3vectors:PutVectors/QueryVectors/GetVectors` (24 ops) verified |
| 2026-12 | Amazon Bedrock AgentCore Harness, Gateway, Cedar Policy, Code Interpreter & Evaluator | `agentcore-member-services`, `agentcore`, `agentcore-code-interpreter` | `AWS::BedrockAgentCore::*` + `bedrock-agentcore` (82 ops) verified |
| 2026-12 | Amazon Bedrock Automated Reasoning Checks & Guardrail integration | `bedrock-automated-reasoning` | `AWS::Bedrock::AutomatedReasoningPolicy` + `bedrock-runtime:ApplyGuardrail` verified |
| 2026-12 | Amazon Bedrock Data Automation Blueprints & Projects | `bedrock-data-automation` | `AWS::Bedrock::Blueprint/DataAutomationProject` + `bedrock-data-automation-runtime:InvokeDataAutomationAsync` verified |
| 2026-12 | Amazon Bedrock Flows declarative serverless AI DAGs | `bedrock-flows-orchestration` | `AWS::Bedrock::Flow/FlowVersion/FlowAlias` + `bedrock-agent-runtime:InvokeFlow` verified |
| 2026-12 | Amazon S3 Metadata V2 (AWS-managed Journal & Inventory Iceberg tables) | `s3-metadata-governance` | `AWS::S3::Bucket.MetadataConfiguration` + `s3:GetBucketMetadataConfiguration` verified |
| 2026-12 | Amazon Bedrock AgentCore Runtime (Python 3.13 code runtime) + 5-Plane Composed Pilot | `strands-agentcore-lakehouse`, `regulated-claims-copilot` | `AWS::BedrockAgentCore::Runtime` + `bedrock-agentcore:InvokeAgentRuntime` verified |

## Verification Matrix Across All 15 Labs (Zero AWS Spend)

Every lab in `labs/` is verified at **four independent offline layers**:
1. **CloudFormation Schema Proof:** `cfn-lint 1.64.0` with `--parameters`, zero `E3001`/`E3006` exemptions, and `W1031` enforced.
2. **AWS SDK Wire-Contract Proof (`botocore.stub.Stubber`):** Real `boto3` clients (`s3vectors`, `s3tables`, `athena`, `dsql`, `bedrock-runtime`, `bedrock-data-automation-runtime`, `bedrock-agent-runtime`, `bedrock-agentcore`, `cleanrooms`, `lambda`) validate every live API call's exact parameter names, types, and response structures against `botocore 1.45.8` service models.
3. **Local AWS Service Emulation (`moto`):** Real local S3, DynamoDB, Glue, and CloudWatch Logs APIs exercise Lambda handlers and persistence logic end-to-end with zero AWS credentials.
4. **Domain, Policy & Teardown Proofs:** Deterministic positive/negative controls, `cedarpy` policy equivalence + mutant rejection, real Lambda zip packaging verification, and 3-valued teardown classification (`unknown` is never `clean`).
