---
name: aws-frugal-pricing-auditor
description: >-
  Audits AWS lab price cards for dated list prices, single-source consistency,
  zero free-tier assumptions, and low idle/single-run spend. Use when updating
  pricing estimates, reviewing manifests and plan.py output, or checking live
  AWS public bulk price lists without AWS credentials.
---

# AWS Frugal Pricing Auditor

Use this skill to enforce the pricing contract in `docs/LIFECYCLE.md` across every lab.

## Rules from `docs/LIFECYCLE.md`

1. **Three explicit scopes:** Every price card must report:
   - `single_run` (line items + `total_estimate_usd`)
   - `idle_day` (deployed but unused)
   - `persistent_charges_if_not_destroyed`
2. **No free-tier or credit assumptions:** Never claim "$0 via free tier", "0-cost at 1 demo user", or "free with credits". Always state list price before any free tier or credits.
3. **Single source of truth:** Derive `excluded_by_default` directly from `manifest.json["frugal_defaults"]` so `plan.py`, `manifest.json`, and `README.md` can never contradict each other.
4. **Honest measurement labels:** Keep `measured: false` (`estimate_unmeasured`) until reconciled against an actual AWS billing statement.

## Commands

```bash
# Audit all labs' plan.py price cards and README prose
python tools/aws_research.py pricing-audit

# Query public AWS Bulk Price List offer URLs (no AWS account required)
python tools/aws_research.py pricing-fetch --service Bedrock
python tools/aws_research.py pricing-fetch --service S3
```

If the `aws-pricing-mcp-server` MCP tool is available, cross-check per-unit prices for `us-west-2` and record the review date in `manifest.json["price_snapshot_date"]`.
