---
name: aws-whats-new-radar
description: >-
  Scans live AWS What's New Data and AI announcements and diffs bundled
  cfn-lint CloudFormation schemas against existing labs to surface net-new
  frugal lab candidates. Use when asked to research the latest AWS Data or AI
  launches, run a radar diff, or update docs/AWS_RADAR.md and ROADMAP.md.
  Do not use for deep API reference or regional availability lookups (use
  aws-docs-researcher) or Well-Architected reviews (use
  aws-well-architected-architect).
---

# AWS What's New & CFN Coverage Radar

Keep `pueo-labs/aws-labs` ahead of genuinely new AWS Data and AI launches while filtering out marketing noise and always-on minimum-spend traps.

## Deterministic Workflow ($0.00 AWS Spend)

1. **Use a local RSS fixture by default. Omit the fixture only with explicit approval for live public AWS RSS access.**
   ```bash
   python tools/aws_research.py whats-new --topic data-ai --limit 25 --offline-xml fixture.xml
   ```
   Replace `fixture.xml` with a repository-relative fixture path.
2. **Diff `cfn-lint` flagship Data & AI resource types against existing labs:**
   ```bash
   python tools/aws_research.py radar-diff --markdown-out /tmp/cfn-coverage.md
   ```
   This surfaces net-new `AWS::Bedrock::*`, `AWS::BedrockAgentCore::*`, `AWS::S3Tables::*`, `AWS::S3Vectors::*`, `AWS::DSQL::*`, and `AWS::CleanRooms::*` types not yet covered in `labs/`.
3. **Verify regional availability & SDK wire shapes before proposing a lab:**
   ```bash
   python tools/aws_docs.py regional-matrix <AWS::Service::Resource>
   python tools/aws_docs.py api-ref <service> --search <keyword>
   ```
4. **Apply the Frugality & Signal Gate:**
   Read [references/triage-criteria.md](references/triage-criteria.md) when deciding between `deployable-lab` vs `docs-only-watching`.

## Automated Weekly Cadence

`.github/workflows/aws-radar.yml` runs every Monday at 14:00 UTC (`$0` AWS credentials) and syncs a single pinned GitHub Radar Digest issue.
