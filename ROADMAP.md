# Roadmap

## 0. Plan the lab contract
Establish the repo and the [lifecycle contract](docs/LIFECYCLE.md). No cloud resources at this stage.

## 1. AgentCore
- **Member Operations Sandbox** (`labs/agentcore-member-services/`): **live verified (`2026-12-21`, `us-west-2`, `amazon.nova-lite-v1:0`, `12/12` checks + `clean: true` teardown)**. Deploys an all-native AWS architecture via CloudFormation: API Gateway HTTP API (throttled), Cognito User Pool + JWT authorizer (`AllowAdminCreateUserOnly: true`), serverless Web BFF Lambda (`web_handler.py` + live HTML UI with 3-step tour and inline SVG architecture/policy flow diagrams), Bedrock Converse model-only comparison, AgentCore `Harness`, `Gateway`, `PolicyEngine` + conditional `$5,000` Cedar `ENFORCE` (`<= $5,000` auto-disbursement vs `> $5,000` JSON-RPC `-32002` deny), Amazon DynamoDB On-Demand (`PAY_PER_REQUEST`) ledger persistence, synthetic Lambda MCP tools, and 1-day CloudWatch LogGroups. Includes cross-platform Python and shell lifecycle scripts, synthetic credit-union fixtures, redacted live AWS UI screenshots, and independently verified full-stack clean teardown (`17/17` absent, `0` remaining).
- **Equipment checkout desk** (`labs/agentcore/`): planned companion narrative. Build one offline preview and one minimal CloudFormation stack. Verify a successful MCP tool call, an enforced denial with no backend effect, and complete teardown.
- Opt-in follow-on variants after base validation: Dogwood temporal policies (`when temporal`), delegated Cognito/OBO custom-claim identity, Guardrail output redaction, on-demand Lambda Evaluator, or a custom Rust Runtime sharing the same fixture and checks. Keep memory, search, extra tools, and continuous evaluation opt-in.

## 2. Grow the catalog selectively
- **Bedrock inference:** one pinned model, a few fixed prompts, latency and token receipts. The simple baseline for an agent lab.
- **Data query economics:** S3 plus Athena over a tiny synthetic partitioned dataset. Compare bytes scanned with and without partition pruning and show the workgroup cutoff and teardown of results.
- **Document retrieval:** test keyword vs managed retrieval on a small synthetic golden set. Publish only if the chosen backing store and ingest pipeline fit the frugality bar; costly always-on configurations are docs-only.
- **Event-driven data handling:** a few synthetic records through a serverless event pipeline if it teaches a useful pattern not covered elsewhere.

These are candidates, not promises or deployable examples. Review AWS releases for useful capability changes, not to mirror every announcement.

## Versioning and evidence
Give each lab a manifest version, template digest, source links, exact supported region/model/tool versions, evidence tier, price snapshot/date and known limitations. Tag versioned artifacts and pin any launch link to the exact release, never main. Published labels: **planned**, **offline validated**, **live verified** (with date/scope), and **stale**. Keep **watching** separate from verified labs. Use no AWS credentials in public CI. Refresh a lab when service changes invalidate its claims; don't silently promote a preview. Extract reusable modules with documented inputs/outputs, permission assumptions, fixture-free examples and what changes before production.
