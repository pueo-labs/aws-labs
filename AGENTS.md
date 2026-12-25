# AWS Labs Agent Instructions

This repository (`pueo-labs/aws-labs`) is a curated, frugal, Infrastructure-as-Code library of research prototypes showcasing the latest AWS Data and AI services across realistic fictional industry scenarios.

## Non-Negotiable Principles

1. **Zero AWS spend by default:** Never invoke paid AWS APIs, never assume AWS credentials exist, and never deploy live cloud infrastructure unless the human explicitly authorizes a sandbox run with `--sandbox-confirm yes-sandbox` and a 12-digit `--allowed-account-id`.
2. **Schema-authentic IaC:** Never invent CloudFormation resource properties. Always verify every resource type and property against `cfn-lint` provider schemas using `python tools/aws_research.py cfn-schema <ResourceType>` and run `python -m cfnlint <template> --parameters ...` with zero errors and zero `W1031` naming warnings.
3. **Honest evidence tiers:** Keep **planned**, **offline validated**, **live verified** (digest-bound with date/region/model), and **stale** strictly distinct. Simulated offline checks must never masquerade as live AWS results.
4. **Frugal by design:** No NAT Gateways, no provisioned throughput, no always-on managed Memory, no continuous Evaluations, no VPC endpoints, and no free-tier or credit assumptions in price cards. Every price card must be dated and separate single-run, idle-day, and persistent charges.
5. **Unconditional, verified teardown:** Write run inventory immediately after `create-stack` returns, fall back to CloudFormation stack discovery when local inventory is absent, delete stacks in any non-deleted state (including `ROLLBACK_COMPLETE` / `ROLLBACK_FAILED`), and treat any failed or unknown check as **not clean** (`clean: false`).
6. **Clean prose and privacy:** Use 100% fictional synthetic fixtures. Never commit AWS account IDs, credentials, passwords, or raw logs. Avoid em-dashes and en-dashes in templates and documentation.

## Available Agent Skills (`.agents/skills/`)

- `aws-whats-new-radar`: Scan AWS What's New launches for Data & AI services, filter noise, and evaluate whether a capability warrants a new frugal lab.
- `aws-cfn-schema-architect`: Inspect exact `cfn-lint` schemas and author least-privilege, parameter-validated CloudFormation templates.
- `aws-frugal-pricing-auditor`: Audit dated list-price cards across labs, enforce single-source pricing, and catch free-tier assumptions or manifest drift.
- `aws-lab-scaffolder`: Scaffold and validate a complete new industry lab with synthetic fixtures, offline validator, unit tests, and catalog entry.
- `aws-teardown-verifier`: Design and verify interrupted-deploy recovery, idempotent destroy, and read-only `verify_clean` proofs.

## Local Research & Validation Commands (Zero AWS Credentials)

```bash
# Search CloudFormation resource schemas bundled in cfn-lint
python tools/aws_research.py cfn-schema --search AWS::S3Vectors
python tools/aws_research.py cfn-schema AWS::S3Vectors::Index --region us-west-2

# Scan latest AWS Data & AI announcements (public RSS, no AWS account)
python tools/aws_research.py whats-new --topic data-ai --limit 15

# Audit all labs for manifest, pricing, cfn-lint, and hygiene compliance
python tools/aws_research.py lab-audit --strict

# Audit pricing cards across all labs
python tools/aws_research.py pricing-audit

# Run full repository offline test suite
pytest -q
```
