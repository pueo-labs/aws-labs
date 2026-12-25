---
name: aws-whats-new-radar
description: >-
  Scans recent AWS What's New announcements and CloudFormation resource schemas
  to identify new AWS Data and AI capabilities worth building into frugal labs.
  Use when asked to research the latest AWS services, check new AWS launches,
  update the aws-labs roadmap, or triage which announcements earn a prototype.
---

# AWS What's New Radar

Use this skill to keep `pueo-labs/aws-labs` focused on genuinely new, high-leverage AWS Data and AI services without mirroring every announcement blindly.

## Workflow

1. **Pull recent Data & AI launches (zero AWS credentials):**
   ```bash
   python tools/aws_research.py whats-new --topic data-ai --limit 25
   ```
   When offline or running deterministic tests, pass `--offline-xml <fixture.xml>`.
   If the `aws-knowledge-mcp-server` MCP server is connected, supplement RSS summaries with official documentation pages and regional availability tables.

2. **Check CloudFormation IaC readiness locally:**
   Never recommend a service for an IaC lab without checking whether native CloudFormation resource schemas exist in `cfn-lint`:
   ```bash
   python tools/aws_research.py cfn-schema --search AWS::Bedrock
   python tools/aws_research.py cfn-schema --search AWS::S3Vectors
   python tools/aws_research.py cfn-schema --search AWS::S3Tables
   python tools/aws_research.py cfn-schema --search AWS::DSQL
   ```

3. **Apply the Frugality & Signal Gate:**
   A service qualifies for a deployable prototype lab only if:
   - It introduces a distinct capability (not a minor SDK parameter tweak).
   - It can run on **pay-per-use / serverless pricing** with near-`$0.00/day` idle cost when stopped or destroyed.
   - Its core claim can be demonstrated with a **positive control + deliberate negative control** using 100% synthetic industry data.
   - Always-on minimum-spend services (NAT Gateways, provisioned throughput, idle OpenSearch OCU floors, large cluster minimums) belong under **Watching / Docs-only**, not default deployable stacks.

4. **Output format:**
   Produce a dated table with:
   - Service & Launch Date
   - CloudFormation Resource Types (`verified` vs `custom-resource-only`)
   - Plausible Fictional Industry Scenario
   - Frugality Verdict (`deployable-lab` vs `docs-only-watching`)
   - Exact Official Doc URLs
