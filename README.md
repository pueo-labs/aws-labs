# AWS Labs

Small, versioned infrastructure-as-code labs for AWS data and AI. See what a service adds, deploy it in a sandbox if you choose, validate real behavior, and verify cleanup. Each lab should also yield a reusable starting point, with the demonstration data and disposable settings kept separate.

**Status:** planning / first offline-validated lab. The Member Operations AgentCore lab is offline validated and labeled ready-for-sandbox-test; no lab is live-verified in this repository yet. No launch button, live service, AWS account, or credentials are bundled.

## Start here

1. [AgentCore: Credit Union Member Operations Sandbox](labs/agentcore-member-services/README.md). Offline-validated Harness + Gateway + Policy lab with a synthetic membership, loan DENY control, and extensibility workflow. [Offline preview](catalog/agentcore-member-services/).
2. [AgentCore: a governed equipment checkout desk](labs/agentcore/README.md). Planned companion lab: see a model use a real tool, a policy stop a disallowed action, and evidence distinguish the two.
3. [Lifecycle and cost contract](docs/LIFECYCLE.md). What preview, deployment, verification, and destruction must prove.
4. [Roadmap and release policy](ROADMAP.md). Data and AI candidates, versioning, and what earns a verified badge.
5. [Catalog index](catalog/index.html). Account-free static local previews (simulated outputs labeled).

## Intended layout

| Path | Purpose |
| --- | --- |
| `catalog/` | Account-free static local preview and cost estimator; simulated outputs labeled |
| `labs/<slug>/` | A focused lesson, synthetic fixtures, CloudFormation, portable checks, production notes, and its manifest |
| `modules/` | Extracted reusable IaC only after a lab proves the boundary; no forced dependency on the catalog |
| `docs/` | Lifecycle, cost, lab coverage and maintainer guidance |

The target workflow is **Preview → Plan → Deploy → Validate & play → Destroy & verify**. Preview and offline checks should require no AWS account. Live applies are explicit and sandbox-only. The launch option, when implemented, takes you to AWS to review, not directly to a billable apply. Never publish private deployment configuration, customer data, identity material or raw logs.

Not affiliated with or endorsed by AWS.
