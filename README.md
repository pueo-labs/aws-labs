# AWS Labs

Small, versioned infrastructure-as-code labs for AWS data and AI. See what a service adds, deploy a real native-AWS prototype in an isolated sandbox if you choose, validate real behavior, and verify teardown. Each lab aims to yield a reusable starting point while keeping synthetic demonstration fixtures and disposable settings separate.

**Status:** first live-verified native-AWS lab (`2026-12-21`, `us-west-2`, clean teardown verified). The [AgentCore Member Operations Sandbox](labs/agentcore-member-services/README.md) deploys an end-to-end Cognito-authenticated API Gateway HTTP API + Serverless Web BFF + Amazon Bedrock + AgentCore Harness + Gateway + conditional `$5,000` Cedar Policy `ENFORCE` + DynamoDB On-Demand Ledger + Lambda stack (`12/12` live checks passed; full-stack teardown verified `clean: true` across `17/17` resource checks). No AWS account, credentials, or auto-applying launch button are bundled.

## Experimental prototype & disclaimer

- **Learning and exploration only:** This public repository is an unofficial collection of experimental prototypes, architecture explorations, and validation tests focused on current AWS data and AI patterns. Code is provided **"as is"** without warranty of any kind, may evolve, and is **not production-ready** and **not financial, legal, compliance, or security advice**.
- **Fictional synthetic fixtures only:** All members, applicants, balances, loans, and transactions are 100% fictional synthetic examples. Zero real company data, zero real PII, and zero personal attribution are stored or published here.
- **Frugal by design with explicit approvals:** Every demo is designed to keep sandbox spend minimal (targeting under a couple of dollars total; under $1 estimate target for the AgentCore Member Operations lab) with dated list-price estimates, explicit sandbox confirmation flags (`--sandbox-confirm yes-sandbox`), throttled API routes, Cognito-gated endpoints, on-demand serverless storage (`PAY_PER_REQUEST`), bounded iterations/tokens, and verified teardown.
- **No AWS affiliation:** Not affiliated with, sponsored by, or endorsed by Amazon Web Services. Operators are solely responsible for reviewing IAM permissions, security boundaries, and AWS pricing before deploying anything into an isolated sandbox account.

## Start here

1. [AgentCore: Credit Union Member Operations Sandbox](labs/agentcore-member-services/README.md). Live-verified (`2026-12-21`, `us-west-2`, `amazon.nova-lite-v1:0`, `12/12` checks + `17/17` clean destroy verified) native-AWS Web UI (API Gateway HTTP API + Cognito JWT + BFF Lambda) with interactive SVG architecture/policy diagrams, comparing standalone Bedrock Converse against AgentCore Harness + Gateway + conditional `$5,000` Cedar Policy `ENFORCE` (`<= $5,000` auto-disbursement persisted to DynamoDB On-Demand vs `> $5,000` hard-blocked with JSON-RPC `-32002`) + CloudWatch audit proof. [Offline static preview](catalog/agentcore-member-services/).
2. [AgentCore: a governed equipment checkout desk](labs/agentcore/README.md). Planned companion lab: see a model use a real tool, a policy stop a disallowed action, and evidence distinguish the two.
3. [Lifecycle and cost contract](docs/LIFECYCLE.md). What preview, deployment, verification, and destruction must prove.
4. [Roadmap and release policy](ROADMAP.md). Data and AI candidates, versioning, and what earns a verified badge.
5. [Catalog index](catalog/index.html). Account-free static local previews (simulated outputs labeled).

## Intended layout

| Path | Purpose |
| --- | --- |
| `catalog/` | Account-free static local preview and cost estimator; simulated outputs labeled |
| `labs/<slug>/` | A focused lesson, synthetic fixtures, CloudFormation, native-AWS web UI/BFF, portable checks, screenshots, and its manifest |
| `modules/` | Extracted reusable IaC only after a lab proves the boundary; no forced dependency on the catalog |
| `docs/` | Lifecycle, cost, lab coverage and maintainer guidance |

The target workflow is **Preview -> Plan -> Deploy -> Validate & play -> Destroy & verify**. Preview and offline checks require no AWS account. Live applies are explicit and sandbox-only. Never publish private deployment configuration, customer data, identity material, AWS account IDs, passwords, or raw logs.

Not affiliated with or endorsed by AWS.
