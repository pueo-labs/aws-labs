# Roadmap

## 0. Lab Contract & Shared Hardening (Completed)
- Established the [lifecycle and frugality contract](docs/LIFECYCLE.md).
- Built `shared/aws_labs_core/` providing early-inventory deploys, missing-inventory fallback teardown, 3-valued `classify_teardown` (where `unknown` is never `clean`), strict `--offline` vs live separation, single-source pricing derived from `frugal_defaults`, and digest-bound claim freshness (`render_claims.py`).
- Added zero-credential GitHub Actions CI (`.github/workflows/ci.yml`), automated Weekly AWS Data & AI Radar (`.github/workflows/aws-radar.yml`), weekly Dependabot (`.github/dependabot.yml`), a runnable stdio MCP server (`tools/aws_labs_mcp.py`), a 12-rule Policy-as-Code & Template-to-Cost-Model gate (`tools/policy_gate.py`, `policies/aws_labs.guard`, `pricing/us-west-2.json`), a Live Local Python Architecture Studio (`tools/lab_ctl.py`), and repo-local Agent Skills + Plugin packaging (`.agents/skills/`, `.claude-plugin/`, `.mcp.json`, `tools/aws_research.py`).

## 1. Agentic AI & Composed Pilot Blueprints (6 Labs)
- **Member Operations Sandbox** (`labs/agentcore-member-services/`): Live-verified baseline (`2026-12-21`, `us-west-2`, `amazon.nova-lite-v1:0`). Hardened in `v0.4.0` with `AllowedTools` pinning, `>= 1` Cedar lower bound + `cedarpy` boundary proofs (`prove_policy.py`), Cognito `LITE` tier, single-source price card, strict venv `cfn-lint --parameters`, read-only `verify_clean.py`, HTTP security headers, JSON logging + X-Ray tracing, and unconditional-destroy `run.py`. Ready for optional re-verification when operator spend is authorized.
- **Equipment Checkout Desk** (`labs/agentcore/`): Offline-validated minimal AgentCore IaC + Cedar policy + interactive browser preview (`catalog/agentcore/`). Ready for live sandbox qualification (#1).
- **Code Interpreter & Evaluator** (`labs/agentcore-code-interpreter/`): Offline-validated `SANDBOX` zero-egress Python analytics + on-demand `CodeBased` Lambda Evaluator rubric.
- **Lambda Durable Functions Regulatory Agent** (`labs/lambda-durable-agent/`): Offline-validated native `DurableConfig` checkpoint-and-replay human-in-the-loop workflow.
- **Strands Agent on AgentCore Runtime + S3 Tables PutRows** (`labs/strands-agentcore-lakehouse/`): Offline-validated Python 3.13 `AWS::BedrockAgentCore::Runtime` + Cedar Gateway `ENFORCE` streaming reorder events directly into Iceberg via `s3tables:PutRows`.
- **Composed 5-Plane Regulated Claims Copilot Blueprint** (`labs/regulated-claims-copilot/`): Production-pilot blueprint uniting S3 Vectors, Automated Reasoning Guardrail, AgentCore Runtime/Cedar, Aurora DSQL + Lambda Durable Functions, and S3 Tables `PutRows` audit lakehouse at `$0.00/day` idle cost.

## 2. Bedrock Safety, Extraction, Orchestration & FinOps Labs (4 Labs)
- **Automated Reasoning Checks** (`labs/bedrock-automated-reasoning/`): Offline-validated formal SMT underwriting rules attached to `AWS::Bedrock::Guardrail`.
- **Bedrock Data Automation** (`labs/bedrock-data-automation/`): Offline-validated custom `DOCUMENT` Blueprint + `DataAutomationProject` + confidence-gated claims routing.
- **Intelligent Prompt Routing & Inference Profiles** (`labs/bedrock-intelligent-routing/`): Offline-validated Nova Lite/Pro cost routing + per-tenant `ApplicationInferenceProfile` cost attribution.
- **Bedrock Flows & Guardrails** (`labs/bedrock-flows-orchestration/`): Offline-validated declarative Flow DAG + topic-denial Guardrail for renewable grid dispatch.

## 3. AI-Native Storage & Distributed Data Labs (5 Labs)
- **Amazon S3 Vectors RAG** (`labs/s3-vectors-rag/`): Offline-validated native `VectorBucket` + cosine `Index` + metadata filtering for clinical protocols.
- **Amazon S3 Tables Iceberg Lakehouse** (`labs/s3-tables-lakehouse/`): Offline-validated managed Iceberg `TableBucket`/`Namespace`/`Table` + Athena `BytesScannedCutoffPerQuery`.
- **Amazon S3 Metadata V2 PII Governance** (`labs/s3-metadata-governance/`): Offline-validated S3 Metadata V2 live Journal & Inventory tables + Athena 100 MB cutoff PII drift auditing.
- **Amazon Aurora DSQL Clearing Ledger** (`labs/aurora-dsql-ledger/`): Offline-validated serverless `AWS::DSQL::Cluster` with IAM-only auth and OCC `40001` retry proofs.
- **AWS Clean Rooms Differential Privacy** (`labs/clean-rooms-privacy-analytics/`): Offline-validated `Collaboration`, `ConfiguredTable`, and `DIFFERENTIAL_PRIVACY` `PrivacyBudgetTemplate`.

## 4. Watching (Docs-Only Until Frugality & CFN Coverage Hold)
- **Amazon Nova 2 Sonic & Nova Forge:** Track pay-per-use streaming audio pricing and custom checkpoint CloudFormation support.
- **SageMaker Unified Studio / Lakehouse One-Click Blueprints:** Evaluate minimal serverless onboarding stacks without idle studio compute.
- **AgentCore Dogwood Temporal Policies & Identity OBO:** Follow-on opt-in variants on top of `agentcore-member-services` and `agentcore`.
- **AWS AI Factories / Provisioned Throughput:** Permanently docs-only (always-on enterprise minimums violate the frugal sandbox bar).

## Versioning and Evidence Policy
Every lab carries a manifest version, template SHA-256 digest, source links, pinned regions/models, dated list-price estimates (never assuming free tier), and honest evidence labels: **planned**, **offline validated**, **live verified** (digest-bound with date/scope), and **stale**. No AWS credentials are ever stored in public CI.
