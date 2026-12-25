# AWS Well-Architected Framework (WAF) Expert Panel Review & Pilot Hardening Log

**Review Date:** `2026-12-25` | **Scope:** All 15 labs, 3 reusable CloudFormation modules, `shared/aws_labs_core/`, `tools/`, `policies/`, `pricing/`, and interactive Studio (`$0.00` AWS spend).

## Panel Composition (Simulated Principal Review)
- **Track 1 (Security, Reliability & Operational Excellence):** Audited every CloudFormation template, IAM trust policy, S3 bucket, Lambda handler, MCP server, and local HTTP Studio.
- **Track 2 (Data/AI Architecture & FinOps):** Audited cross-file parity, `botocore 1.45.8` wire contracts, `pricing/us-west-2.json` multi-meter accuracy, and multi-service pilot composition.

---

## 1. Real Bugs Found & Resolved

| Severity | Finding | Root Cause & Fix Applied |
| --- | --- | --- |
| **P0** | Live `deploy.py` `ValidationError` on `RegionPin` | `shared/aws_labs_core/lifecycle.py` now inspects template `Parameters` before passing `RegionPin` and automatically supplies lowercase `BucketSuffix` when declared. |
| **P0** | Mixed-case `RunId` in lowercase-only S3 Tables / S3 Vectors bucket names | Added lowercase `BucketSuffix` parameter (`^[a-z0-9]{3,24}$`) across `s3-vectors-rag`, `s3-tables-lakehouse`, `strands-agentcore-lakehouse`, and `regulated-claims-copilot`. |
| **P0** | Silent offline fallback on live Lambda (`s3-vectors-rag`, `aurora-dsql-ledger`, `s3-metadata-governance`, `strands-agentcore-lakehouse`) | Exported `VECTOR_INDEX_ARN`, `DSQL_CLUSTER_ID` + `dsql:GetCluster`, and `EXECUTION_MODE: aws` in templates; fixed sibling zip fixture-path fallbacks. |
| **P0** | `labs/agentcore` `ImportModuleError` after live deploy zip overlay | Added `lambda_handler` to `src/desk_engine.py` and aligned `DeskToolFunction` `Handler: desk_engine.lambda_handler`. |
| **P0** | `destroy_cfn_stack` `DELETE_FAILED` on non-empty S3 buckets + no-op `update-stack` waiter hang | `lifecycle.py` now empties stack S3 buckets before `delete-stack` and skips `wait stack-update-complete` on `"No updates are to be performed"`. |
| **P0** | Studio `/api/lab/lambda-durable-agent/invoke` HTTP 500 (`KeyError: 'case_id'`) | `durable_workflow.lambda_handler` now defaults `case` to the first synthetic fixture and honors both `mode="offline"` and `force_offline=True`. |
| **P1** | Path traversal & sensitive repo exposure in `tools/aws_labs_mcp.py`, `tools/policy_gate.py`, and `tools/lab_ctl.py` | Enforced strict slug regexes, repo-root confinement for `offline_xml`, and HTTP 403 blocking of `.git/`, `.runs/`, `.venv/`, and hidden paths. |
| **P1** | Hardcoded developer path in `tools/aws_research.py scaffold` & fake `"mode": "live"` in 2 validators | Fixed scaffolder to emit `LAB_ROOT.parent.parent` + starter `tests/test_lab.py`; migrated `s3-metadata-governance` and `strands-agentcore-lakehouse` to `run_validate_cli`. |

---

## 2. AWS Well-Architected Pillar Upgrades Applied ($0.00 Idle Cost)

| WAF Pillar | Upgrade Enforced Across Repo | Verification Gate |
| --- | --- | --- |
| **Security** | Added **Rule 13 (`SEC_S3_TLS_ONLY_BUCKET_POLICY`)**: every `AWS::S3::Bucket` attaches a TLS-only `BucketPolicy` denying `aws:SecureTransport: false`, `ObjectOwnership: BucketOwnerEnforced`, and `AbortIncompleteMultipartUpload`. Added HTTP security headers (`CSP`, `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy`) to `agentcore-member-services` web BFF. Blocked broad `ManagedPolicyArns` (`AdministratorAccess`, `PowerUserAccess`, `IAMFullAccess`). | `tools/policy_gate.py --strict --sarif` + `policies/aws_labs.guard` |
| **Operational Excellence** | Added **Rule 14 (`OPS_LAMBDA_JSON_LOGGING_AND_TRACING`)**: every `AWS::Lambda::Function` enables native structured `LoggingConfig: {LogFormat: JSON}` and `TracingConfig: {Mode: PassThrough}` ($0 idle cost). Standardized CloudFormation stack tags (`Project`, `Environment`, `lab`, `run-id`). Added SARIF 2.1.0 security export. | `tools/policy_gate.py --strict --sarif` |
| **Reliability** | Added explicit `DeletionPolicy: Delete` / `UpdateReplacePolicy: Delete` on sandbox S3 buckets, DynamoDB tables, and LogGroups; DynamoDB `SSESpecification` + `TimeToLiveSpecification` (`ttl`); `shared/aws_labs_core/aws_client.py` bounded timeouts/standard retries; Athena `ClientRequestToken` idempotency. | `cfn-lint 1.64.0 --parameters` + `pytest` |
| **Cost Optimization (FinOps)** | Multi-meter `pricing/us-west-2.json` v1.1.0 + `tco_benchmarks`, automated `pricing-audit` line-item sum math + target cap verification, automated `price-drift` staleness gate, and interactive **Scale & Architecture TCO Tradeoff Calculator** (`POST /api/tco` + Workbench Card 6). | `tools/aws_research.py pricing-audit` + `price-drift` |
| **Performance & Sustainability** | Composed 5-plane scale-to-zero blueprint (`labs/regulated-claims-copilot/`) proving zero always-on clusters (`$0.00/day` idle) while spanning S3 Vectors, Automated Reasoning, AgentCore Runtime/Cedar, Aurora DSQL + Lambda Durable, and S3 Tables Iceberg `PutRows`. | `labs/regulated-claims-copilot/tests/test_lab.py` |

## 3. Pilot-to-Production Promotion Checklist (When Moving Beyond Sandbox)
1. Enable DynamoDB `PointInTimeRecoverySpecification` and KMS CMKs with automatic rotation (`EnableKeyRotation: true`).
2. Switch Lambda `TracingConfig.Mode` from `PassThrough` to `Active` and set `ReservedConcurrentExecutions` / Dead-Letter Queues (`SQS`).
3. Replace `DeletionPolicy: Delete` with `Retain` on production ledgers/audit tables and set `DeletionProtectionEnabled: true` on Aurora DSQL.
4. Set `AgentCore Runtime` to `NetworkMode: VPC` with private VPC endpoints where corporate egress controls require it.
