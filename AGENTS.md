# AWS Labs Agent Instructions

This repository (`pueo-labs/aws-labs`) is a curated, frugal, Well-Architected Infrastructure-as-Code library of 15 reference prototypes and pilot blueprints showcasing the latest AWS Data and AI services across realistic fictional industry scenarios.

## Non-Negotiable Principles

1. **Zero AWS spend by default:** Never invoke paid AWS APIs, never assume AWS credentials exist, and never deploy live cloud infrastructure unless the human explicitly authorizes a sandbox run with `--sandbox-confirm yes-sandbox` and a 12-digit `--allowed-account-id`.
2. **Schema-authentic & WAF-hardened IaC:** Never invent CloudFormation resource properties or boto3 parameters. Always verify schemas with `python tools/aws_research.py cfn-schema <ResourceType>` and `python tools/aws_docs.py api-ref <service> <Operation>`, lint with `cfnlint.runner.main` (zero `E3001`/`E3006` exemptions, `W1031` enforced), and pass all 14 rules in `python tools/policy_gate.py --strict --sarif <out>`.
3. **Honest digest-bound evidence tiers:** Keep **planned**, **offline validated**, **live verified** (digest-bound with date/region/model), and **stale** strictly distinct (`python tools/aws_research.py claim-audit`).
4. **Frugal by design:** Zero NAT Gateways, zero provisioned capacity, zero managed AgentCore Memory, zero continuous Evaluations, TLS-only S3 buckets (`BucketOwnerEnforced` + 1-day expiry), native Lambda JSON logging + X-Ray `PassThrough`, and zero free-tier assumptions in price cards.
5. **Unconditional, verified teardown:** Write early inventory before CloudFormation waits, empty stack S3 buckets before `delete-stack`, delete `ROLLBACK_COMPLETE`/`ROLLBACK_FAILED` stacks idempotently, redact 12-digit account IDs, and treat any `unknown` or skipped check as **not clean** (`clean: false`).
6. **Clean prose and privacy:** Use 100% fictional synthetic fixtures. Never commit AWS account IDs, credentials, passwords, or raw logs. Avoid em-dashes and en-dashes in templates and documentation.

## Available Agent Skills (`.agents/skills/` - 7 Progressive-Disclosure Skills)

- `aws-docs-researcher`: Look up official AWS documentation, exact `botocore` API reference shapes/limits, and multi-Region CloudFormation resource availability (`tools/aws_docs.py` + `aws-knowledge-mcp-server`).
- `aws-well-architected-architect`: Run 6-pillar AWS Well-Architected reviews, 14-rule Policy-as-Code + SARIF 2.1.0 gates, 4-lab Cedar formal proofs, and scale TCO tradeoff analysis (`tools/policy_gate.py`, `tools/prove_all_cedar.py`, `tools/lab_ctl.py`).
- `aws-whats-new-radar`: Scan live AWS What's New Data & AI RSS launches and run `radar-diff` against `cfn-lint` schemas.
- `aws-cfn-schema-architect`: Author and lint least-privilege, WAF-hardened CloudFormation templates with resolved parameters.
- `aws-frugal-pricing-auditor`: Audit dated list-price cards, `pricing/us-west-2.json` multi-meter SKUs, and `price-drift` freshness.
- `aws-lab-scaffolder`: Scaffold, wire, and register a complete new industry lab with dual-mode handlers, Stubber tests, and catalog/Studio integration.
- `aws-teardown-verifier`: Design and test interrupted-deploy recovery, S3 emptying, repeat cleanup, and 3-valued `verify_clean` proofs.

## Local Research & Verification Commands (`$0.00` AWS Spend)

```bash
# Official AWS docs, API reference shapes, regional CFN matrix & 6-pillar WAF checklist
python tools/aws_docs.py docs-search "well-architected"
python tools/aws_docs.py api-ref s3tables PutRows
python tools/aws_docs.py regional-matrix AWS::S3Vectors::Index
python tools/aws_docs.py waf-checklist --pillar all

# CloudFormation schemas, live What's New RSS, coverage diff, price drift & claim integrity
python tools/aws_research.py cfn-schema AWS::BedrockAgentCore::Runtime --region us-west-2
python tools/aws_research.py whats-new --topic data-ai --limit 15
python tools/aws_research.py radar-diff
python tools/aws_research.py price-drift
python tools/aws_research.py claim-audit

# Full WAF Policy-as-Code (+ SARIF 2.1.0), 4-lab Cedar proofs, 15-lab suite & MCP server
python tools/policy_gate.py --strict --sarif /tmp/aws-labs-waf.sarif
python tools/prove_all_cedar.py
python tools/lab_ctl.py validate-all --run-id AgentCheck01
python tools/aws_labs_mcp.py
pytest -q
```
