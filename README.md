# AWS Labs

[![Offline CI (Zero AWS Credentials)](https://github.com/pueo-labs/aws-labs/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/pueo-labs/aws-labs/actions/workflows/ci.yml)
[![Weekly AWS Data & AI Radar](https://github.com/pueo-labs/aws-labs/actions/workflows/aws-radar.yml/badge.svg)](https://github.com/pueo-labs/aws-labs/actions/workflows/aws-radar.yml)
![Labs](https://img.shields.io/badge/reference_labs-23_prototypes_%26_blueprints-0f6b5c)
![WAF Gate](https://img.shields.io/badge/WAF_policy_gate-14_rules_%2B_SARIF_2.1.0-1f6feb)
![Offline Spend](https://img.shields.io/badge/offline_AWS_spend-%240.00-2da44e)

A frugal, versioned **Infrastructure-as-Code (IaC) reference library** for the latest **AWS Data and AI services** across realistic fictional industries, paired with **AWS Well-Architected Policy-as-Code**, a **Live Local Python Architecture Studio**, and **repo-local Agent Skills & MCP tooling**.

Every lab is engineered to run its full offline verification pyramid (`cfn-lint`, `botocore` wire contracts, `moto`, Cedar policy equivalence proofs, 14-rule WAF security/FinOps gates, and interactive local studio execution) at **$0.00 AWS spend**, while staying structured for clean promotion into an operator-authorized sandbox pilot.

<p align="center">
  <a href="catalog/workbench.html">
    <picture>
      <source media="(prefers-color-scheme: dark)" srcset="docs/assets/studio-workbench-dark.png" />
      <source media="(prefers-color-scheme: light)" srcset="docs/assets/studio-workbench-light.png" />
      <img src="docs/assets/studio-workbench-dark.png" alt="AWS Labs Live Local Python Architecture Studio (System/Light/Dark Cloudscape-inspired UI) showing the 5-Plane Regulated Claims Adjudication Copilot, adaptive SVG enforcement diagram, and interactive controls" width="100%" />
    </picture>
  </a>
</p>

<details>
<summary>View 23-Lab Offline Catalog Overview (adapts automatically to GitHub Light / Dark mode)</summary>
<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/catalog-overview-dark.png" />
    <source media="(prefers-color-scheme: light)" srcset="docs/assets/catalog-overview-light.png" />
    <img src="docs/assets/catalog-overview-dark.png" alt="AWS Labs 15-lab interactive catalog overview with category filters, search, and System/Light/Dark mode" width="100%" />
  </picture>
</p>
</details>

---

[Compare both offline demos in light and dark modes](docs/catalog-appearance.md). The catalog, workbench and previews share a System, Light or Dark choice.

## Why This Library Exists

- **Current AWS Data & AI primitives (as of 12-2026, `71.4%` flagship CFN coverage):** Covers Amazon Bedrock AgentCore (`Runtime`, `RuntimeEndpoint`, `Harness`, `Gateway`, `GatewayRule`, `GatewayRateLimit`, `ConfigurationBundle`, `OAuth2CredentialProvider`, `WorkloadIdentity`, Cedar `Policy`, `BrowserCustom`, `CodeInterpreterCustom`, `Evaluator`, `OnlineEvaluationConfig`), Amazon Bedrock Knowledge Bases on `S3_VECTORS` + `EnforcedGuardrailConfiguration`, Amazon S3 Vectors, Amazon S3 Tables (`PutRows` + `TableBucketPolicy`/`TablePolicy`), Amazon S3 Metadata V2, Amazon Aurora DSQL + `AWS::DSQL::Stream` CDC, AWS Entity Resolution (`SchemaMapping`, `MatchingWorkflow`, `IdNamespace`, `IdMappingWorkflow`), AWS Clean Rooms + `CleanRoomsML` (`TrainingDataset`, `IdMappingTable`, `AnalysisTemplate`), Amazon DataZone V2 / SageMaker Unified Studio (`Domain`, `DomainUnit`, `Project`, `PolicyGrant`), Bedrock Automated Reasoning, Data Automation, Intelligent Prompt Routing, Flows, and AWS Lambda Durable Functions.
- **Verified at five independent offline layers (`$0.00` spend):** Strict `cfn-lint 1.64.0 --parameters` (zero schema exemptions), our **First-Try CFN Deployability Auditor** (`tools/cfn_deployability_audit.py` across all 26 templates), `botocore 1.45.8` `Stubber` wire-contract tests, `moto` local AWS emulation, `cedarpy` formal policy equivalence proofs across all **5 Cedar-governed labs**, and a **76-vector Adversarial Red-Team & Chaos Suite** (`tools/redteam_suite.py`).
- **Production-pilot Well-Architected guardrails:** Enforces 14 automated security, IAM, reliability, observability, and FinOps rules (TLS-only S3 bucket policies, native Lambda JSON logging + X-Ray tracing, zero NAT Gateways, zero provisioned idle compute, and strict template-to-cost-model resource coverage) with SARIF 2.1.0 export, live CloudFormation dependency graph inspection (`tools/cfn_graph.py`), and a Guided AWS Architecture Decision Advisor (`tools/architecture_advisor.py`).
- **Self-updating agentic research workflow:** Ships a runnable **13-tool zero-credential stdio MCP server** (`tools/aws_labs_mcp.py`), **7 progressive-disclosure Agent Skills** (`.agents/skills/` covering AWS Docs & Regional Availability, 6-Pillar Well-Architected Reviews, What's New Radar, CFN Schemas, FinOps Pricing, Lab Scaffolding, and Teardown Proofs with references & CI evals), Claude Code & Antigravity `v2.0.0` plugins, a 1-click `.devcontainer/` setup, a manual GitHub Pages workflow, and a weekly automated AWS Data & AI Radar workflow.

---

## Quickstart (`$0.00` AWS Spend)

```bash
make setup          # Create .venv and install offline verification tools (zero AWS credentials)
make test           # Run full offline pytest suite (IaC, Stubber, moto, Cedar, Red-Team, 13-tool MCP, Studio APIs)
make audit          # Run 4-lab Cedar proof, 56-vector Red-Team, 14-rule WAF gate, lab/pricing/claim audits, ruff
make redteam        # Run 56-vector Adversarial Red-Team & Chaos Resilience Suite ($0 AWS spend)
make validate-all   # Run --offline validation across all 15 labs via tools/lab_ctl.py
make serve-catalog  # Launch Live Local Python Studio, CFN Graph, Advisor & TCO UI at http://127.0.0.1:8787
make mcp            # Start zero-credential 13-tool stdio JSON-RPC 2.0 MCP server (tools/aws_labs_mcp.py)
```

Try the universal 1-touch bounded offline runner on any lab:

```bash
.venv/bin/python tools/lab_ctl.py run --lab regulated-claims-copilot --run-id Demo01 --offline
```

---

## Reference Library (23 Labs & Pilot Blueprints)

| # | Lab | Industry Scenario | Latest AWS Services (CloudFormation) | Evidence Tier | Est. Run / Idle* |
| --- | --- | --- | --- | --- | --- |
| 1 | [regulated-claims-copilot](labs/regulated-claims-copilot/README.md) | Regulated Insurance & Healthcare (**5-Plane Pilot Blueprint**) | `S3Vectors` + `AutomatedReasoning` Guardrail + `AgentCore Runtime`/Cedar + `Aurora DSQL` + `Lambda Durable` + `S3Tables` (`PutRows`) | Offline validated (`2026-12-25`) | ~$0.0385 / $0.00 |
| 2 | [agentcore-member-services](labs/agentcore-member-services/README.md) | Financial Services / Credit Union | AgentCore `Harness`, `Gateway`, Cedar `Policy` (`ENFORCE`), DynamoDB On-Demand, Cognito `LITE`, HTTP API | Live verified baseline (`2026-12-21`); `v0.4.0` hardened | ~$0.0365 / $0.00 |
| 3 | [agentcore](labs/agentcore/README.md) | Media Production & Broadcast | AgentCore `Harness`, `Gateway`, Cedar `PolicyEngine`/`Policy` (`ENFORCE`), Lambda ([Preview](catalog/agentcore/)) | Offline qualified (`2026-12-25`) | ~$0.021 / $0.00 |
| 4 | [strands-agentcore-lakehouse](labs/strands-agentcore-lakehouse/README.md) | Enterprise Supply Chain & Manufacturing | `AWS::BedrockAgentCore::Runtime` (Python 3.13), Gateway Cedar `ENFORCE`, `AWS::S3Tables::Table` (`PutRows`) | Offline validated (`2026-12-24`) | ~$0.015 / $0.00 |
| 5 | [agentcore-code-interpreter](labs/agentcore-code-interpreter/README.md) | Retail Merchandising & Forecasting | `AWS::BedrockAgentCore::CodeInterpreterCustom` (`SANDBOX`), `Evaluator` (`CodeBased` Lambda rubric) | Offline validated (`2026-12-24`) | ~$0.015 / $0.00 |
| 6 | [lambda-durable-agent](labs/lambda-durable-agent/README.md) | Biotech & Pharma Regulatory Ops | `AWS::Lambda::Function` (`DurableConfig` checkpoint-and-replay), Bedrock Nova Lite, DynamoDB On-Demand | Offline validated (`2026-12-24`) | ~$0.004 / $0.00 |
| 7 | [s3-vectors-rag](labs/s3-vectors-rag/README.md) | Healthcare & Clinical Research | `AWS::S3Vectors::VectorBucket`, `Index` (cosine `float32`), `VectorBucketPolicy`, Bedrock Titan Embed v2 | Offline validated (`2026-12-24`) | ~$0.006 / $0.00 |
| 8 | [s3-tables-lakehouse](labs/s3-tables-lakehouse/README.md) | Global Cold-Chain Logistics | `AWS::S3Tables::TableBucket`, `Namespace`, `Table` (`ICEBERG` auto-compaction), Athena `BytesScannedCutoffPerQuery` | Offline validated (`2026-12-24`) | ~$0.005 / $0.00 |
| 9 | [s3-metadata-governance](labs/s3-metadata-governance/README.md) | Cybersecurity & Financial Data Governance | `AWS::S3::Bucket` (`MetadataConfiguration` V2 Journal + Inventory), Athena 100 MB cutoff, Lambda auditor | Offline validated (`2026-12-24`) | ~$0.006 / $0.00 |
| 10 | [aurora-dsql-ledger](labs/aurora-dsql-ledger/README.md) | FinTech & Payment Clearing | `AWS::DSQL::Cluster` (IAM-only auth, zero static passwords), Lambda OCC `40001` retry engine | Offline validated (`2026-12-24`) | ~$0.012 / $0.00 |
| 11 | [clean-rooms-privacy-analytics](labs/clean-rooms-privacy-analytics/README.md) | Retail Media & Healthcare Cohorts | `AWS::CleanRooms::Collaboration`, `Membership`, `ConfiguredTable`, `PrivacyBudgetTemplate` (`DIFFERENTIAL_PRIVACY`) | Offline validated (`2026-12-24`) | ~$0.041 / $0.00 |
| 12 | [bedrock-automated-reasoning](labs/bedrock-automated-reasoning/README.md) | Insurance & Actuarial Underwriting | `AWS::Bedrock::AutomatedReasoningPolicy`, `AutomatedReasoningPolicyVersion`, `Guardrail` | Offline validated (`2026-12-24`) | ~$0.008 / $0.00 |
| 13 | [bedrock-data-automation](labs/bedrock-data-automation/README.md) | Manufacturing QA & Property Claims | `AWS::Bedrock::Blueprint`, `DataAutomationProject`, confidence-gated Lambda + DynamoDB On-Demand | Offline validated (`2026-12-24`) | ~$0.045 / $0.00 |
| 14 | [bedrock-intelligent-routing](labs/bedrock-intelligent-routing/README.md) | B2B SaaS Support & AI FinOps | `AWS::Bedrock::IntelligentPromptRouter`, `ApplicationInferenceProfile`, `Prompt` / `PromptVersion` | Offline validated (`2026-12-24`) | ~$0.008 / $0.00 |
| 15 | [bedrock-flows-orchestration](labs/bedrock-flows-orchestration/README.md) | Energy Grid & Renewable Dispatch | `AWS::Bedrock::Flow`, `FlowVersion`, `FlowAlias`, `Guardrail`, Lambda telemetry node | Offline validated (`2026-12-24`) | ~$0.005 / $0.00 |
| 16 | [bedrock-kb-s3vectors](labs/bedrock-kb-s3vectors/README.md) | Legal & Regulatory Compliance Intelligence | `AWS::Bedrock::KnowledgeBase` (`StorageConfiguration.Type: S3_VECTORS`), `DataSource` (`DELETE`), `EnforcedGuardrailConfiguration` | Offline validated (`2026-12-25`) | ~$0.010 / $0.00 |
| 17 | [dsql-cdc-iceberg-stream](labs/dsql-cdc-iceberg-stream/README.md) | Capital Markets Trade Surveillance & Risk | `AWS::DSQL::Cluster` + `AWS::DSQL::Stream` (JSON CDC), `Kinesis` (`ON_DEMAND`), `S3Tables` `TableBucketPolicy`/`TablePolicy` + `PutRows` | Offline validated (`2026-12-25`) | ~$0.050 / $0.00* |
| 18 | [agentcore-browser-online-eval](labs/agentcore-browser-online-eval/README.md) | E-Commerce & Travel Supplier Compliance | `AWS::BedrockAgentCore::BrowserCustom` (`BrowserSigning` + S3 recording), `Evaluator`, `OnlineEvaluationConfig` | Offline validated (`2026-12-25`) | ~$0.016 / $0.00 |
| 19 | [agentcore-gateway-traffic-governance](labs/agentcore-gateway-traffic-governance/README.md) | Telecom & Multi-Tenant B2B AI Platform | `AWS::BedrockAgentCore::RuntimeEndpoint`, `WorkloadIdentity`, `GatewayRateLimit` (RPM/TPM), Cedar `Policy` (`ENFORCE`) | Offline validated (`2026-12-25`) | ~$0.014 / $0.00 |
| 20 | [entity-resolution-patient-dedup](labs/entity-resolution-patient-dedup/README.md) | Healthcare Interoperability & Master Patient Index | `AWS::EntityResolution::SchemaMapping` (Hashed PII), `MatchingWorkflow` (`RULE_MATCHING`), Glue Table, `S3Tables` Policy | Offline validated (`2026-12-25`) | ~$0.009 / $0.00 |
| 21 | [agentcore-gateway-rules-oauth](labs/agentcore-gateway-rules-oauth/README.md) | B2B Wealth Advisory & Partner Integrations | `AWS::BedrockAgentCore::GatewayRule` (circuit breaker), `ConfigurationBundle`, `OAuth2CredentialProvider` | Offline validated (`2026-12-25`) | ~$0.003 / $0.00 |
| 22 | [clean-rooms-ml-id-mapping](labs/clean-rooms-ml-id-mapping/README.md) | Retail Media Lookalike Modeling & Attribution | `AWS::CleanRooms::IdMappingTable`, `IdNamespaceAssociation`, `AnalysisTemplate`, `CleanRoomsML::TrainingDataset`, `EntityResolution::IdMappingWorkflow` | Offline validated (`2026-12-25`) | ~$0.049 / $0.00 |
| 23 | [datazone-unified-governance](labs/datazone-unified-governance/README.md) | Enterprise Data Mesh & AI Governance | `AWS::DataZone::Domain` (V2 / SageMaker Unified Studio), `DomainUnit`, `Project`, `PolicyGrant`, Glue Data Product | Offline validated (`2026-12-25`) | ~$0.006 / $0.00 |

*\*All price figures are unmeasured list-price estimates dated `2026-12-24` before any free tier or promotional credits. Full digest-bound matrix in [docs/LAB_MATRIX.md](docs/LAB_MATRIX.md).*

---

## Documentation & Deep Dives

Detailed architecture, security governance, pricing methodology, and agent tooling live in dedicated docs:

| Document | What It Covers |
| --- | --- |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | System architecture, 4-layer offline verification pyramid, 14-rule WAF Policy-as-Code + SARIF 2.1.0 gate, Live Studio & TCO APIs |
| [docs/WAF_EXPERT_REVIEW.md](docs/WAF_EXPERT_REVIEW.md) | AWS Well-Architected Framework pillar scorecard, bug-hunt resolutions, and pilot-to-production promotion checklist |
| [docs/LIFECYCLE.md](docs/LIFECYCLE.md) | `Preview -> Plan -> Deploy -> Validate -> Destroy & verify` contract, sandbox guards, and 3-valued teardown (`unknown != clean`) |
| [docs/AGENT_PLUGINS.md](docs/AGENT_PLUGINS.md) | 7 progressive-disclosure Agent Skills (`.agents/skills/` + references + evals), `v2.0.0` Claude Code & Antigravity plugins, 10-tool stdio MCP server, and `aws_docs.py` |
| [docs/AWS_RADAR.md](docs/AWS_RADAR.md) | Live AWS What's New Data & AI launch tracking, `radar-diff` CFN coverage report, and `price-drift` auditing |
| [docs/LAB_MATRIX.md](docs/LAB_MATRIX.md) | Auto-generated, zero-drift table of all 23 labs bound to `manifest.json`, `plan.py`, and template SHA-256 digests |
| [docs/SANDBOX_BUDGET_GUIDE.md](docs/SANDBOX_BUDGET_GUIDE.md) | Live sandbox budget planner for all 23 labs (`10-min smoke` vs `1-hour live demo` vs `1-day workshop`, idle clock alerts, and recommended AWS Budgets caps) |
| [modules/README.md](modules/README.md) | 3 reusable, fixture-free CloudFormation modules (`agentcore-policy-gateway`, `frugal-serverless-web-bff`, `frugal-s3-athena-workgroup`) |
| [ROADMAP.md](ROADMAP.md) | Completed waves, watched AWS services, and evidence-tier graduation policy |

---

## Repository Layout

| Path | Responsibility |
| --- | --- |
| `labs/<slug>/` | Self-contained industry prototype: `README.md`, `manifest.json`, `infra/template.yaml`, `src/`, `fixtures/`, `scripts/`, `tests/` |
| `modules/` | Reusable CloudFormation modules verified with `cfn-lint`, `policy_gate.py`, and `moto` |
| `shared/aws_labs_core/` | Shared lifecycle engine (sandbox allowlists, early inventory, S3 bucket emptying on destroy, 3-valued `classify_teardown`, account redaction, bounded `botocore` config, claim freshness) |
| `tools/` | `lab_ctl.py` (CLI + Live Studio + Graph/Red-Team/Advisor/TCO APIs), `policy_gate.py` (14-rule WAF + SARIF), `redteam_suite.py` (56-vector Red-Team & Chaos), `cfn_graph.py` (real CFN dependency graph), `architecture_advisor.py` (8-pattern tradeoff matcher), `prove_all_cedar.py`, `aws_docs.py`, `aws_research.py`, `aws_labs_mcp.py` (13-tool stdio MCP) |
| `policies/` & `pricing/` | AWS CloudFormation Guard DSL rules (`policies/aws_labs.guard`) and dated multi-meter AWS list prices (`pricing/us-west-2.json`) |
| `.agents/` & `.claude-plugin/` | Cross-harness Agent Skills, plugin/marketplace manifests, and `.mcp.json` server config |
| `catalog/` | Zero-dependency offline browser catalog (`index.html`) and Live Local Python Architecture Studio (`workbench.html`) |

---

## Experimental Prototype & Disclaimer

- **Learning and reference use only:** Unofficial collection of experimental prototypes and pilot reference blueprints for AWS Data and AI services. Provided **"as is"** without warranty; not production-ready out of the box and not financial, legal, medical, compliance, or security advice.
- **100% synthetic fixtures:** Zero real customer data, zero real PII, and zero private credentials or AWS account IDs are stored in this repository.
- **Strict sandbox authorization:** Live cloud deployments require explicit `--sandbox-confirm yes-sandbox` and a 12-digit `--allowed-account-id`, use pay-per-use serverless defaults, and include verified teardown where any unknown check fails.
- **No AWS affiliation:** Not affiliated with, sponsored by, or endorsed by Amazon Web Services.
