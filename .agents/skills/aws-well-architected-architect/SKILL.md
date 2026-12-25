---
name: aws-well-architected-architect
description: >-
  Conducts AWS Well-Architected Framework (6-pillar) architecture reviews,
  enforces 14-rule Policy-as-Code security/FinOps gates with SARIF 2.1.0
  output, runs formal Cedar proofs, and models scale TCO tradeoffs (1k to 10M
  requests/month). Use when asked to review an AWS architecture for best
  practices, run a Well-Architected review, harden a prototype into a
  production pilot, or compare serverless vs always-on AWS TCO. Do not use for
  low-level cfn-lint syntax fixes alone (use aws-cfn-schema-architect).
---

# AWS Well-Architected Architecture Advisor & Reviewer

Evaluate and harden AWS Data & AI reference prototypes against all 6 pillars of the **AWS Well-Architected Framework** (Security, Reliability, Operational Excellence, Performance Efficiency, Cost Optimization, Sustainability) plus the Generative AI and Data Analytics Lenses.

## Deterministic Review Workflow ($0.00 AWS Spend)

1. **Pull the 6-pillar checklist mapped to repo enforcement gates:**
   ```bash
   python tools/aws_docs.py waf-checklist --pillar all
   ```
2. **Run the 14-rule WAF Policy-as-Code & Template-to-Cost-Model Gate (+ SARIF 2.1.0):**
   ```bash
   python tools/policy_gate.py --strict --sarif /tmp/aws-labs-waf.sarif
   ```
3. **Run Formal Cedar Policy Proofs across all Cedar-governed labs:**
   ```bash
   python tools/prove_all_cedar.py
   ```
4. **Run Digest-Bound Claim Honesty & Price-Drift Audits:**
   ```bash
   python tools/aws_research.py claim-audit
   python tools/aws_research.py price-drift
   ```
5. **Quantify Scale TCO Tradeoffs (`pricing/us-west-2.json`):**
   Call MCP tool `aws_waf_tco_advisor` (or `POST /api/tco` via `make serve-catalog`) across `vector_rag`, `serverless_sql`, `prompt_routing`, and `iceberg_lakehouse` at `1k`, `100k`, `1M`, and `10M` requests/month.

## Progressive Disclosure References

- Read [references/waf-6-pillars-pilot-matrix.md](references/waf-6-pillars-pilot-matrix.md) when producing a pilot-to-production promotion checklist or advising on trade-offs between sandbox frugality (`$0/day` idle) and enterprise production hardening.

## Review Output Structure

Group findings into:
1. **Blocking Defects (P0/P1):** Broken IAM/env wiring, unmodeled billable resources, policy-gate violations, or silent fallbacks.
2. **Zero-Idle WAF Pilot Upgrades:** Controls enforceable right now at `$0.00/day` idle (TLS-only S3 bucket policies, native Lambda JSON logging + X-Ray `PassThrough`, bounded `botocore` timeouts/retries, idempotency tokens, Cedar `ENFORCE`).
3. **Production Promotion Controls:** Paid controls deferred until production signoff (KMS CMK rotation, DynamoDB PITR, DSQL `DeletionProtectionEnabled: true`, SQS DLQs, VPC endpoints).
