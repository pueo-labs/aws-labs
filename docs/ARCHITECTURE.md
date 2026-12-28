# Architecture, Verification Pyramid & Studio Reference

This document details the engineering architecture behind `pueo-labs/aws-labs` so the root [README.md](../README.md) stays concise and scannable.

## 1. Four-Layer Offline Verification Pyramid (`$0.00` AWS Spend)

Every lab in `labs/` and reusable module in `modules/` passes four independent verification layers in `.github/workflows/ci.yml` with zero AWS credentials:

```mermaid
flowchart TB
  L1["Layer 1: CloudFormation Schema Proof\ncfn-lint 1.64.0 --parameters (zero E3001/E3006 exemptions, W1031 enforced)"]
  L2["Layer 2: 14-Rule WAF Policy-as-Code & Cost-Model Gate\ntools/policy_gate.py + policies/aws_labs.guard + pricing/us-west-2.json + SARIF 2.1.0"]
  L3["Layer 3: AWS SDK Wire Contracts & Local Emulation\nbotocore 1.45.8 Stubber + moto CloudFormation/S3/DynamoDB/Glue/Logs"]
  L4["Layer 4: Formal Cedar Equivalence, Domain Controls & Teardown Proofs\ntools/prove_all_cedar.py (4 labs, 39 cases) + 3-valued classify_teardown + claim-audit"]
  L1 --> L2 --> L3 --> L4
```

## 2. 14-Rule WAF Policy-as-Code & Template-to-Cost-Model Gate

Enforced natively by `tools/policy_gate.py --strict --sarif <path>` and expressed in AWS CloudFormation Guard DSL at [policies/aws_labs.guard](../policies/aws_labs.guard):

| # | Rule ID | Pillar | Enforcement |
| --- | --- | --- | --- |
| 1 | `IAM_NO_ADMIN_WILDCARD` | Security | Blocks inline `*` / `service:*` on `*` and broad `ManagedPolicyArns` (`AdministratorAccess`, `PowerUserAccess`, `IAMFullAccess`). |
| 2 | `IAM_NO_ROOT_TRUST` | Security | Blocks `:root` or `*` principals in `AssumeRolePolicyDocument`. |
| 3 | `FINOPS_NO_NAT_GATEWAY` | Cost Optimization | Blocks NAT Gateways, provisioned RDS/Redshift/OpenSearch/EKS always-on idle burn. |
| 4 | `FINOPS_NO_PROVISIONED_DDB` | Cost Optimization | Requires `BillingMode: PAY_PER_REQUEST` on all DynamoDB tables. |
| 5 | `FINOPS_LOG_RETENTION_BOUNDED` | Cost Optimization | Requires CloudWatch `LogGroup` `RetentionInDays <= 7`. |
| 6 | `SEC_S3_PRIVATE_AND_ENCRYPTED` | Security | Requires `BucketEncryption`, all 4 `PublicAccessBlockConfiguration` booleans, and `LifecycleConfiguration`. |
| 7 | `SEC_COGNITO_ADMIN_CREATE_AND_LITE` | Security & FinOps | Requires Cognito `UserPoolTier: LITE` and `AllowAdminCreateUserOnly: true`. |
| 8 | `SEC_AGENTCORE_MEMORY_DISABLED` | Security & FinOps | Prohibits managed `AWS::BedrockAgentCore::Memory` by default and wildcard `AllowedTools`. |
| 9 | `SEC_DSQL_DELETION_UNPROTECTED_SANDBOX` | Reliability | Requires `DeletionProtectionEnabled: false` on sandbox Aurora DSQL clusters for clean teardown. |
| 10 | `SEC_CODE_INTERPRETER_SANDBOX_MODE` | Security | Requires `NetworkMode: SANDBOX` (zero internet egress) on `CodeInterpreterCustom`. |
| 11 | `FINOPS_ATHENA_BYTES_CUTOFF` | Cost Optimization | Requires `BytesScannedCutoffPerQuery <= 104857600` (100 MB) on Athena WorkGroups. |
| 12 | `COST_MODEL_RESOURCE_COVERAGE` | Cost Optimization | Cross-checks every billable `AWS::*` resource against [pricing/us-west-2.json](../pricing/us-west-2.json) and each lab's `plan.py` price card. |
| 13 | `SEC_S3_TLS_ONLY_BUCKET_POLICY` | Security | Requires an `AWS::S3::BucketPolicy` denying `aws:SecureTransport: false` on every S3 bucket. |
| 14 | `OPS_LAMBDA_JSON_LOGGING_AND_TRACING` | Operational Excellence | Requires `LoggingConfig.LogFormat: JSON` and `TracingConfig.Mode: PassThrough` (or `Active`) on every Lambda. |

## 3. Live Local Python Architecture Studio (`make serve-catalog`)

`tools/lab_ctl.py serve-catalog` binds to `127.0.0.1:8787`, restricts static serving strictly to safe documentation/catalog directories (blocking `.git/` and `.runs/` with HTTP `403`), and exposes live local JSON APIs (`$0.00` AWS spend):

| Endpoint | Purpose |
| --- | --- |
| `GET /api/health` | Signals Live Local Python Studio connectivity to `catalog/workbench.html` |
| `GET /api/labs` | Lists all 15 labs with versions, template SHA-256 digests, and claim freshness |
| `GET /api/lab/<slug>/artifacts` | Returns live `manifest.json`, `infra/template.yaml`, Python sources (`src/`, `lambda/`, `backend/`, `webapp/`), and fixtures |
| `GET /api/lab/<slug>/graph` | Parses `infra/template.yaml` into real resource nodes, `!Ref`/`!GetAtt`/`!Sub`/`DependsOn` edges, and billable service annotations (`tools/cfn_graph.py`) |
| `GET /api/lab/<slug>/plan` | Executes the lab's real `scripts/plan.py` dry-run and returns the price card |
| `POST /api/lab/<slug>/validate` | Executes the lab's real `scripts/validate.py --offline` and returns its receipt |
| `POST /api/lab/<slug>/audit` | Runs the 14-rule `tools/policy_gate.py --lab <slug>` gate |
| `POST /api/lab/<slug>/invoke` | Invokes the lab's real Python `lambda_handler` (or offline engine) with custom JSON input |
| `POST /api/redteam` | Executes the 56-vector Adversarial Red-Team & Chaos Resilience Suite (`tools/redteam_suite.py`) across one lab or the entire repo |
| `POST /api/advisor` | Runs the Guided AWS Data & AI Architecture Decision Advisor (`tools/architecture_advisor.py`) with "Why Not X?" tradeoffs and monthly TCO |
| `GET /api/tco/benchmarks` & `POST /api/tco` | Computes monthly frugal serverless vs always-on comparator TCO across 1k to 10M req/mo using `pricing/us-west-2.json` |

## 4. Shared Lifecycle Engine (`shared/aws_labs_core/`)

- **Sandbox isolation:** Mandatory `--sandbox-confirm yes-sandbox` and STS 12-digit `--allowed-account-id` match before any CloudFormation API call.
- **Interrupted-deploy resilience:** Writes run inventory immediately after `create-stack` / `update-stack` before waiting; `destroy.py` deletes `ROLLBACK_COMPLETE` stacks, empties stack S3 buckets first to prevent `BucketNotEmpty`, and remains idempotent across repeat runs.
- **3-valued teardown (`classify_teardown`):** Classifies every resource into `absent | present | unknown`; any `present`, `unknown` (e.g., `AccessDenied`), or missing expected observation sets `clean: false`.
- **Digest-bound claims (`render_claims.py` + `claim-audit`):** Binds `live_verified` claims to exact `infra/template.yaml` SHA-256 bytes and prevents stale hand-maintained claims.
- **Post-quantum cryptographic trust inventory ([docs/PQ_TRUST_INVENTORY.md](PQ_TRUST_INVENTORY.md)):** Machine-checkable per-hop inventory (`policies/pq_trust_inventory.json`, audited by `tools/pq_inventory.py audit --strict`) separating RFC 10024 TLS key exchange from peer X.509/SigV4/JWT authentication, KMS/storage encryption at rest, ephemeral fixtures, and release/artifact signing without inferring PQ protection from HTTPS-only policies or green offline CI.
