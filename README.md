# AWS Labs

A frugal, versioned Infrastructure-as-Code (IaC) research library for the **latest AWS Data and AI services**, paired with repo-local **Agent Skills & Plugins** to continuously track new AWS launches, verify exact CloudFormation schemas offline, audit list-price cards, and enforce zero-orphan teardown.

**Current footprint (`2026-12-25`):** **15 reference labs & blueprints** (1 live-verified baseline hardened to `v0.4.0`, 13 focused latest-service prototypes, and 1 composed 5-plane regulated AI pilot blueprint), **3 reusable CloudFormation modules**, **14-rule AWS Well-Architected Policy-as-Code, SARIF 2.1.0 & Template-to-Cost-Model gate** ([policy_gate.py](tools/policy_gate.py), [aws_labs.guard](policies/aws_labs.guard), [pricing/us-west-2.json](pricing/us-west-2.json)), a **zero-credential stdio MCP server** ([aws_labs_mcp.py](tools/aws_labs_mcp.py)), **5 Agent Skills**, a **Live Local Python Architecture Studio + TCO Scale Calculator** (`make serve-catalog`), **weekly self-updating AWS Data & AI Radar** ([aws-radar.yml](.github/workflows/aws-radar.yml)), **100% offline CI with zero AWS credentials**, and **$0.00 AWS spend**. See [docs/WAF_EXPERT_REVIEW.md](docs/WAF_EXPERT_REVIEW.md) for the full Well-Architected audit and pilot-hardening scorecard.

## Experimental prototype & disclaimer

- **Learning and exploration only:** Unofficial collection of experimental prototypes, architecture explorations, and validation tests focused on current AWS data and AI patterns. Code is provided **"as is"** without warranty of any kind and is **not production-ready** and **not financial, legal, medical, compliance, or security advice**.
- **100% fictional synthetic fixtures:** Zero real company data, zero real PII, and zero personal attribution are stored or published here.
- **Zero-AWS-spend offline default:** Every lab runs unit tests, strict `cfn-lint --parameters` checks, domain logic simulations, and negative controls completely locally with **$0.00 AWS spend**. Live sandbox applies require explicit `--sandbox-confirm yes-sandbox` and a 12-digit `--allowed-account-id`, use pay-per-use serverless defaults, and include verified teardown where any unknown or skipped check is never clean.
- **No AWS affiliation:** Not affiliated with, sponsored by, or endorsed by Amazon Web Services.

## Lab Library (15 AWS Data & AI Prototypes & Pilot Blueprints)

| # | Lab | Industry Scenario | Latest AWS Services (CloudFormation) | Evidence Tier | Est. Single Run / Idle* |
| --- | --- | --- | --- | --- | --- |
| 1 | [agentcore-member-services](labs/agentcore-member-services/README.md) | Financial Services / Credit Union | AgentCore `Harness`, `Gateway`, Cedar `Policy` (`ENFORCE`), DynamoDB On-Demand, Cognito `LITE`, HTTP API | Live verified baseline (`2026-12-21`); `v0.4.0` hardened offline | ~$0.0365 / $0.00 |
| 2 | [agentcore](labs/agentcore/README.md) | Media Production & Broadcast | AgentCore `Harness`, `Gateway`, Cedar `PolicyEngine`/`Policy` (`ENFORCE`), Lambda ([Preview](catalog/agentcore/)) | Offline validated (`2026-12-24`) | ~$0.021 / $0.00 |
| 3 | [s3-vectors-rag](labs/s3-vectors-rag/README.md) | Healthcare & Clinical Research | `AWS::S3Vectors::VectorBucket`, `Index` (cosine `float32`), `VectorBucketPolicy`, Bedrock Titan Embed v2 | Offline validated (`2026-12-24`) | ~$0.006 / $0.00 |
| 4 | [s3-tables-lakehouse](labs/s3-tables-lakehouse/README.md) | Global Cold-Chain Logistics | `AWS::S3Tables::TableBucket`, `Namespace`, `Table` (`ICEBERG` auto-compaction), Athena `BytesScannedCutoffPerQuery` | Offline validated (`2026-12-24`) | ~$0.005 / $0.00 |
| 5 | [aurora-dsql-ledger](labs/aurora-dsql-ledger/README.md) | FinTech & Payment Clearing | `AWS::DSQL::Cluster` (IAM-only auth, zero static passwords), Lambda OCC `40001` retry engine | Offline validated (`2026-12-24`) | ~$0.012 / $0.00 |
| 6 | [bedrock-automated-reasoning](labs/bedrock-automated-reasoning/README.md) | Insurance & Actuarial Underwriting | `AWS::Bedrock::AutomatedReasoningPolicy`, `AutomatedReasoningPolicyVersion`, `Guardrail` | Offline validated (`2026-12-24`) | ~$0.008 / $0.00 |
| 7 | [bedrock-data-automation](labs/bedrock-data-automation/README.md) | Manufacturing QA & Property Claims | `AWS::Bedrock::Blueprint`, `DataAutomationProject`, confidence-gated Lambda + DynamoDB On-Demand | Offline validated (`2026-12-24`) | ~$0.045 / $0.00 |
| 8 | [bedrock-intelligent-routing](labs/bedrock-intelligent-routing/README.md) | B2B SaaS Support & AI FinOps | `AWS::Bedrock::IntelligentPromptRouter`, `ApplicationInferenceProfile`, `Prompt` / `PromptVersion` | Offline validated (`2026-12-24`) | ~$0.008 / $0.00 |
| 9 | [bedrock-flows-orchestration](labs/bedrock-flows-orchestration/README.md) | Energy Grid & Renewable Dispatch | `AWS::Bedrock::Flow`, `FlowVersion`, `FlowAlias`, `Guardrail`, Lambda telemetry node | Offline validated (`2026-12-24`) | ~$0.005 / $0.00 |
| 10 | [lambda-durable-agent](labs/lambda-durable-agent/README.md) | Biotech & Pharma Regulatory Ops | `AWS::Lambda::Function` (`DurableConfig` checkpoint-and-replay), Bedrock Nova Lite, DynamoDB On-Demand | Offline validated (`2026-12-24`) | ~$0.004 / $0.00 |
| 11 | [agentcore-code-interpreter](labs/agentcore-code-interpreter/README.md) | Retail Merchandising & Forecasting | `AWS::BedrockAgentCore::CodeInterpreterCustom` (`SANDBOX`), `Evaluator` (`CodeBased` Lambda rubric) | Offline validated (`2026-12-24`) | ~$0.015 / $0.00 |
| 12 | [clean-rooms-privacy-analytics](labs/clean-rooms-privacy-analytics/README.md) | Retail Media & Healthcare Cohorts | `AWS::CleanRooms::Collaboration`, `Membership`, `ConfiguredTable`, `PrivacyBudgetTemplate` (`DIFFERENTIAL_PRIVACY`) | Offline validated (`2026-12-24`) | ~$0.041 / $0.00 |
| 13 | [s3-metadata-governance](labs/s3-metadata-governance/README.md) | Cybersecurity & Financial Data Governance | `AWS::S3::Bucket` (`MetadataConfiguration` V2 Journal + Inventory), Athena 100 MB cutoff, Lambda auditor | Offline validated (`2026-12-24`) | ~$0.006 / $0.00 |
| 14 | [strands-agentcore-lakehouse](labs/strands-agentcore-lakehouse/README.md) | Enterprise Supply Chain & Manufacturing | `AWS::BedrockAgentCore::Runtime` (Python 3.13), Gateway Cedar `ENFORCE`, `AWS::S3Tables::Table` (`PutRows`) | Offline validated (`2026-12-24`) | ~$0.015 / $0.00 |
| 15 | [regulated-claims-copilot](labs/regulated-claims-copilot/README.md) | Regulated Insurance & Healthcare (5-Plane Pilot Blueprint) | `S3Vectors` + `AutomatedReasoning` Guardrail + `AgentCore Runtime`/Cedar + `Aurora DSQL` + `Lambda Durable` + `S3Tables` (`PutRows`) | Offline validated (`2026-12-25`) | ~$0.0385 / $0.00 |

*\*All price figures are unmeasured list-price estimates dated `2026-12-24` before any free tier or promotional credits. Never guaranteed.*

## Agentic Research Skills & Plugins (Zero AWS Credentials)

This repository ships cross-harness **Agent Skills** (`agentskills.io` `SKILL.md` standard), **Claude Code & Antigravity plugin manifests**, official **AWS MCP server templates**, and a deterministic Python CLI (`tools/aws_research.py`) so coding agents can research new AWS services, inspect exact CloudFormation schemas, audit price cards, scaffold new labs, and verify teardown logic without spending a cent on AWS.

See [docs/AGENT_PLUGINS.md](docs/AGENT_PLUGINS.md) and [AGENTS.md](AGENTS.md) for full details.

| Component | Path | Purpose |
| --- | --- | --- |
| 5 Modular Agent Skills | `.agents/skills/` | `aws-whats-new-radar`, `aws-cfn-schema-architect`, `aws-frugal-pricing-auditor`, `aws-lab-scaffolder`, `aws-teardown-verifier` |
| Plugin Bundles | `.claude-plugin/`, `.agents/plugins/` | Drop-in plugin/marketplace packaging for Claude Code and Antigravity |
| Local Stdio MCP Server | `tools/aws_labs_mcp.py`, `.mcp.json` | Runnable JSON-RPC 2.0 MCP server (`aws-labs-local`) + official AWS Knowledge, Pricing & IaC MCP configs |
| Policy-as-Code & Cost Gate | `tools/policy_gate.py`, `policies/aws_labs.guard`, `pricing/us-west-2.json` | 12-rule IAM, security, FinOps, and template-to-cost-model resource coverage verification |
| Deterministic Research CLI | `tools/aws_research.py` | `whats-new`, `cfn-schema`, `pricing-fetch`, `lab-audit --strict`, `pricing-audit`, `generate-matrix`, `scaffold` |
| Weekly AWS Radar Workflow | `.github/workflows/aws-radar.yml` | Scheduled Monday UTC GitHub Actions workflow pulling live AWS What's New Data & AI RSS & CFN schema snapshots |

## Quickstart (Zero AWS Account Required)

```bash
make setup          # Create .venv and install offline tools (cfn-lint, cedarpy, moto, boto3, pytest, ruff)
make test           # Run full offline suite (155+ tests: unit, Cedar, Stubber, moto CFN, MCP, policy gate, Studio API)
make audit          # Run Cedar proof, 12-rule policy_gate, strict lab-audit, pricing-audit, and ruff across all 14 labs
make validate-all   # Run --offline validation across all 14 labs via tools/lab_ctl.py
make radar          # Pull live public AWS What's New Data & AI RSS feed (zero AWS credentials)
make serve-catalog  # Launch Live Local Python Architecture Studio at http://127.0.0.1:8787/catalog/workbench.html
make mcp            # Start zero-credential stdio JSON-RPC 2.0 MCP server (tools/aws_labs_mcp.py)

# Inspect any CloudFormation schema locally or scaffold a new frugal lab
.venv/bin/python tools/aws_research.py cfn-schema AWS::BedrockAgentCore::Runtime
.venv/bin/python tools/aws_research.py scaffold s3-metadata-audit --title "S3 Metadata Audit" --industry "Media"
```

Open [catalog/index.html](catalog/index.html) or [catalog/workbench.html](catalog/workbench.html) locally in any browser (or run `make serve-catalog` to connect the **Live Local Python Architecture Studio** backend) for the interactive zero-spend 14-lab studio with inline SVG architecture diagrams, live subprocess execution of `validate.py`, `policy_gate.py`, `plan.py`, and real Python handlers, real CloudFormation YAML & source inspection, and adjustable cost cards. See [docs/LAB_MATRIX.md](docs/LAB_MATRIX.md) (auto-generated from manifests and template SHA-256 digests), [docs/AWS_RADAR.md](docs/AWS_RADAR.md) (live Dec 2026 AWS Data & AI launch radar), and [modules/README.md](modules/README.md) (3 extracted reusable CloudFormation modules).

## Repository Layout

| Path | Purpose |
| --- | --- |
| `labs/<slug>/` | Focused industry prototype: `README.md`, `manifest.json`, `infra/template.yaml`, `src/`, `fixtures/`, `scripts/`, `tests/` |
| `shared/aws_labs_core/` | Shared lifecycle engine: sandbox allowlists, early inventory writes, fallback destroy, 3-valued `verify_clean` (`unknown != clean`), and digest-bound claim freshness |
| `tools/aws_research.py` | Zero-credential research CLI for AWS What's New RSS, local `cfn-lint` schema introspection, public bulk pricing, and lab audits |
| `.agents/skills/` & `.claude-plugin/` | Cross-harness Agent Skills and plugin/marketplace definitions |
| `catalog/` | Zero-dependency offline browser catalog and interactive previews |
| `modules/` | Reusable IaC extraction criteria and shared pattern notes |
| `docs/` | [Lifecycle & cost contract](docs/LIFECYCLE.md), [Agent Plugins guide](docs/AGENT_PLUGINS.md), and [Roadmap](ROADMAP.md) |

The target workflow is **Preview -> Plan -> Deploy -> Validate & play -> Destroy & verify**. Never publish private deployment configuration, customer data, identity material, AWS account IDs, passwords, or raw logs.

Not affiliated with or endorsed by AWS.
