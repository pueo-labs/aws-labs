# AWS Docs MCP & Offline Fallback Reference

## 1. Connecting Official AWS Knowledge MCP (Zero AWS Account)

`.mcp.json` registers only the local stdio server. Remote use requires separate operator configuration and approval:

- **Remote Official Docs:** `https://knowledge-mcp.global.api.aws` (`aws-knowledge-mcp-server`)
- **Local Deterministic Fallback:** `python3 tools/aws_labs_mcp.py` (`aws-labs-local`, tool `aws_docs_and_regional_check`)

## 2. Offline-First Rule for CI and Air-Gapped Environments

- `tools/aws_docs.py api-ref` and `tools/aws_docs.py regional-matrix` require **zero network access and zero AWS credentials**; they read directly from `botocore` and `cfn-lint` provider schemas installed in `.venv`.
- Use `--fetch` on `tools/aws_docs.py docs-search` only during interactive research sessions when public HTTPS to `docs.aws.amazon.com` is allowed.

## 3. Citing Sources in `labs/<slug>/manifest.json`

Every lab manifest must include verified official URLs under `sources_reviewed`:
- Service User Guide (`https://docs.aws.amazon.com/...`)
- CloudFormation Resource Reference (`https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/...`)
- Official Pricing Page (`https://aws.amazon.com/<service>/pricing/`)
