# Roadmap

## 0. Plan the lab contract
Establish the repo and the [lifecycle contract](docs/LIFECYCLE.md). No cloud resources at this stage.

## 1. AgentCore
- **Member Operations Sandbox** (`labs/agentcore-member-services/`): offline-validated lab with catalog preview, CloudFormation (Harness, Gateway, Policy ENFORCE, Lambda tools), lifecycle scripts, and synthetic credit-union fixtures. Live status: ready-for-sandbox-test (not live-verified in-repo).
- **Equipment checkout desk** (`labs/agentcore/`): planned companion narrative. Build one offline preview and one minimal CloudFormation stack. Verify a successful MCP tool call, an enforced denial with no backend effect, and complete teardown.
- Add delegated identity or temporal policy variants only after validating a base. A small custom Rust Runtime variant may reuse the same fixture and checks. Keep memory, search, extra tools and continuous evaluation opt-in.

## 2. Grow the catalog selectively
- **Bedrock inference:** one pinned model, a few fixed prompts, latency and token receipts. The simple baseline for an agent lab.
- **Data query economics:** S3 plus Athena over a tiny synthetic partitioned dataset. Compare bytes scanned with and without partition pruning and show the workgroup cutoff and teardown of results.
- **Document retrieval:** test keyword vs managed retrieval on a small synthetic golden set. Publish only if the chosen backing store and ingest pipeline fit the frugality bar; costly always-on configurations are docs-only.
- **Event-driven data handling:** a few synthetic records through a serverless event pipeline if it teaches a useful pattern not covered elsewhere.

These are candidates, not promises or deployable examples. Review AWS releases for useful capability changes, not to mirror every announcement.

## Versioning and evidence
Give each lab a manifest version, template digest, source links, exact supported region/model/tool versions, evidence tier, price snapshot/date and known limitations. Tag versioned artifacts and pin any launch link to the exact release, never main. Published labels: **planned**, **offline validated**, **live verified** (with date/scope), and **stale**. Keep **watching** separate from verified labs. Use no AWS credentials in public CI. Refresh a lab when service changes invalidate its claims; don't silently promote a preview. Extract reusable modules with documented inputs/outputs, permission assumptions, fixture-free examples and what changes before production.
