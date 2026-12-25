---
name: aws-docs-researcher
description: >-
  Retrieves authoritative AWS official documentation, API reference parameter
  shapes, and multi-Region CloudFormation resource availability with zero AWS
  credentials. Use when asked to look up AWS docs, check exact boto3 API
  parameters or limits, verify whether a CloudFormation resource is available
  in specific AWS Regions, or ground design decisions in official AWS guides.
  Do not use for scanning What's New marketing announcements (use
  aws-whats-new-radar) or editing templates (use aws-cfn-schema-architect).
---

# AWS Docs & API Reference Researcher

Ground every AWS API call, service limit, and regional deployment decision in authoritative AWS documentation and bundled service models instead of model memory.

## Tool Priority Order ($0.00 AWS Spend)

1. **Official AWS Knowledge MCP Server (if connected via `.mcp.json`):**
   Query `aws-knowledge-mcp-server` (`https://knowledge-mcp.global.api.aws`) for the latest AWS documentation pages, Well-Architected guidance, and regional availability.
2. **Local Repo MCP (`aws-labs-local`) or CLI (`tools/aws_docs.py`):**
   Always verify exact wire-level SDK shapes and CloudFormation regional availability deterministically:
   ```bash
   # Search curated official AWS Data, AI & WAF docs (add --fetch for live public excerpt)
   python tools/aws_docs.py docs-search "s3 tables putrows" --fetch

   # Inspect exact botocore API docs, required fields, enums, and min/max limits
   python tools/aws_docs.py api-ref s3tables PutRows
   python tools/aws_docs.py api-ref bedrock-agentcore InvokeAgentRuntime

   # Check CloudFormation resource availability across AWS Regions offline
   python tools/aws_docs.py regional-matrix AWS::S3Vectors::Index --regions us-west-2 us-east-1 eu-west-1 ap-northeast-1
   ```
3. **CloudFormation Schema Verification:**
   Cross-check exact template property names with:
   ```bash
   python tools/aws_research.py cfn-schema AWS::BedrockAgentCore::Runtime --region us-west-2
   ```

## Progressive Disclosure References

- Read [references/mcp-and-offline-fallback.md](references/mcp-and-offline-fallback.md) if `aws-knowledge-mcp-server` is unavailable or when citing official AWS docs in a lab `manifest.json` `sources_reviewed` array.

## Output Standard

Always return:
- Exact AWS service, API operation or CloudFormation type, and `botocore` / `cfn-lint` verified limits (payload sizes, length bounds, enums).
- Regional availability table (`us-west-2`, `us-east-1`, `eu-west-1`, `ap-northeast-1`).
- Direct official `https://docs.aws.amazon.com/...` URLs (never fabricated paths).
