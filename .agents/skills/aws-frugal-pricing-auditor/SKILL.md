---
name: aws-frugal-pricing-auditor
description: >-
  Audits AWS lab price cards, multi-meter pricing/us-west-2.json accuracy,
  billable CloudFormation resource cost model coverage, price freshness drift,
  and scale TCO comparisons with zero AWS credentials. Use when adding or
  updating plan.py price cards, checking pricing/us-west-2.json, verifying
  every billable resource is modeled with zero free-tier claims, or running
  pricing-audit and price-drift. Do not use for IAM or security checks (use
  aws-well-architected-architect).
---

# AWS Frugal Pricing & FinOps Auditor

Enforce honest, dated, single-source list-price estimates across every lab and verify every billable CloudFormation resource is modeled.

## Deterministic Workflow ($0.00 AWS Spend)

1. **Audit line-item math, target caps, and zero free-tier wording across all 15 labs:**
   ```bash
   python tools/aws_research.py pricing-audit
   ```
2. **Check `pricing/us-west-2.json` snapshot freshness (<= 30 days) and lab alignment:**
   ```bash
   python tools/aws_research.py price-drift
   ```
   Add `--live-index` only with explicit approval for a public network request.
3. **Verify 100% template-to-cost-model resource coverage (Rule 12):**
   ```bash
   python tools/policy_gate.py --strict
   ```
   Every billable `AWS::*` resource deployed in `infra/template.yaml` must map to a `pricing/us-west-2.json` entry and appear in `plan.py` `price_card.single_run` (and never appear in `excluded_by_default`).
4. **Run scale TCO tradeoffs (1k to 10M req/mo):**
   Use MCP tool `aws_waf_tco_advisor` or `POST /api/tco` on `make serve-catalog`.

## Progressive Disclosure References

- Read [references/pricing-rules.md](references/pricing-rules.md) when adding a new AWS service SKU to `pricing/us-west-2.json` or reconciling multi-meter pricing (Bedrock tokens, AgentCore vCPU + GB-hr memory, S3 Vectors 3-meter, Clean Rooms 32-CRPU floor).
