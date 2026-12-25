# Agent Skills, Plugins & AWS MCP Integration

`pueo-labs/aws-labs` ships native agent customizations so AI coding assistants (Antigravity, Claude Code, Codex, Cursor, Copilot) can research new AWS Data & AI services, validate CloudFormation schemas locally, audit frugal price cards, scaffold new labs, and verify teardown safety with **$0.00 AWS spend**.

## 1. Modular Agent Skills (`.agents/skills/`)

Built to the open [Agent Skills (`SKILL.md`)](https://agentskills.io) standard with progressive disclosure:

| Skill | Trigger Focus | Deterministic Backing Tool |
| --- | --- | --- |
| `aws-whats-new-radar` | Track latest AWS Data & AI announcements and triage lab candidates | `python tools/aws_research.py whats-new` |
| `aws-cfn-schema-architect` | Inspect exact `cfn-lint` schemas and author least-privilege frugal IaC | `python tools/aws_research.py cfn-schema` |
| `aws-frugal-pricing-auditor` | Audit dated price cards, single-source consistency, zero free-tier claims | `python tools/aws_research.py pricing-audit` / `pricing-fetch` |
| `aws-lab-scaffolder` | Build a new industry lab obeying the full lifecycle contract | `shared/aws_labs_core/` + `lab-audit --strict` |
| `aws-teardown-verifier` | Design and test interrupted deploys, fallback destroy, and `unknown != clean` | `classify_teardown` + stubbed `aws` unit suites |

## 2. Cross-Harness Plugin Packaging

- **Antigravity:** Auto-discovers `.agents/skills/` and `.agents/plugins/aws-labs-research/plugin.json` plus root `AGENTS.md`.
- **Claude Code:** Packaged via `.claude-plugin/plugin.json` and `.claude-plugin/marketplace.json` so the repository can be added as a plugin marketplace directly.
- **MCP Servers (`.mcp.json`):** Pre-configured with our runnable local server plus 3 official AWS MCP servers:
  - `aws-labs-local` (`python3 tools/aws_labs_mcp.py`, zero-dependency JSON-RPC 2.0 over stdio exposing 6 tools: `aws_cfn_schema_lookup`, `aws_boto3_operation_lookup`, `aws_whats_new_data_ai`, `aws_policy_and_cost_scan`, `aws_lab_validate_offline`, `aws_lab_list`)
  - `aws-knowledge-mcp-server` (`https://knowledge-mcp.global.api.aws`, zero AWS account required)
  - `aws-pricing-mcp-server` (`uvx awslabs.aws-pricing-mcp-server@latest`)
  - `aws-iac-mcp-server` (`uvx awslabs.aws-iac-mcp-server@latest`)
- **Automated Weekly AWS Radar (`.github/workflows/aws-radar.yml`):** Runs every Monday at 14:00 UTC (or on manual dispatch) with zero AWS credentials to pull live AWS What's New Data & AI announcements and latest `cfn-lint` schema inventories into GitHub Actions job summaries and artifacts.

## 3. Zero-Credential Research CLI Examples

```bash
# Scan live AWS What's New RSS for Data & AI launches (no AWS credentials)
python tools/aws_research.py whats-new --topic data-ai --limit 15

# Query exact CloudFormation resource properties from cfn-lint 1.64.0
python tools/aws_research.py cfn-schema --search AWS::S3Tables
python tools/aws_research.py cfn-schema AWS::Lambda::Function

# Check public AWS Bulk Price List offer URLs (no AWS credentials)
python tools/aws_research.py pricing-fetch --service Bedrock

# Audit all 15 labs for 14-rule WAF Policy-as-Code, Cedar equivalence, claim integrity, pricing & drift
python tools/prove_all_cedar.py
python tools/policy_gate.py --strict --sarif /tmp/aws-labs-waf.sarif
python tools/aws_research.py lab-audit --strict
python tools/aws_research.py pricing-audit
python tools/aws_research.py price-drift
python tools/aws_research.py claim-audit
python tools/aws_research.py radar-diff

# Start the zero-credential stdio MCP server
python tools/aws_labs_mcp.py
```
