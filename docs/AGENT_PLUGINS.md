# Agent Skills, Plugins & AWS MCP Integration

`pueo-labs/aws-labs` ships **v2.0.0** cross-harness agent customizations built to the open [Agent Skills (`agentskills.io`)](https://agentskills.io) 3-stage progressive-disclosure standard (lean `SKILL.md` + 1-level-deep `references/` + deterministic backing tools + automated selection & execution evals in `.agents/skills/evals.json`), paired with a runnable **13-tool zero-credential stdio MCP server** with no external server registration.

## 1. Seven Progressive-Disclosure Agent Skills (`.agents/skills/`)

| Skill | Trigger Focus | On-Demand Reference (`references/`) | Deterministic Backing Tool |
| --- | --- | --- | --- |
| `aws-docs-researcher` | Official AWS docs, `botocore` API limits & shapes, multi-Region CFN availability | `mcp-and-offline-fallback.md` | `tools/aws_docs.py` + `aws-knowledge-mcp-server` |
| `aws-well-architected-architect` | 6-pillar AWS Well-Architected review, pilot hardening, SARIF 2.1.0, scale TCO tradeoffs | `waf-6-pillars-pilot-matrix.md` | `tools/policy_gate.py --sarif`, `tools/prove_all_cedar.py`, `tools/lab_ctl.py` |
| `aws-whats-new-radar` | Live AWS What's New Data & AI RSS + `cfn-lint` schema coverage diff | `triage-criteria.md` | `tools/aws_research.py whats-new` / `radar-diff` |
| `aws-cfn-schema-architect` | Exact `cfn-lint` schemas, least-privilege IAM, WAF template invariants | `template-invariants.md` | `tools/aws_research.py cfn-schema` + `cfnlint.runner.main` |
| `aws-frugal-pricing-auditor` | Dated price cards, multi-meter `pricing/us-west-2.json`, `price-drift`, cost coverage | `pricing-rules.md` | `tools/aws_research.py pricing-audit` / `price-drift` |
| `aws-lab-scaffolder` | End-to-end new industry lab scaffolding, dual-mode code, Stubber & catalog registration | `registration-checklist.md` | `tools/aws_research.py scaffold` + `generate-matrix` |
| `aws-teardown-verifier` | Interrupted-deploy recovery, S3 emptying, repeat cleanup, 3-valued `verify_clean` | `known-bad-teardown-matrix.md` | `shared/aws_labs_core/lifecycle.py` + `verify_clean.py` |

## 2. Cross-Harness Plugin & MCP Packaging (`v2.0.0`)

- **Antigravity:** Auto-discovers `.agents/skills/*/SKILL.md`, `.agents/plugins/aws-labs-research/plugin.json` (`v2.0.0`), and root `AGENTS.md`.
- **Claude Code:** Packaged via `.claude-plugin/plugin.json` (`v2.0.0`) and `.claude-plugin/marketplace.json` (`v2.0.0`).
- **MCP Servers (`.mcp.json`):**
  - `aws-labs-local` (`python3 -I tools/aws_labs_mcp.py`, runnable JSON-RPC 2.0 stdio server negotiating MCP `2026-07-28` and `2024-11-05`, exposing **13 tools**: `aws_cfn_schema_lookup`, `aws_boto3_operation_lookup`, `aws_whats_new_data_ai`, `aws_policy_and_cost_scan`, `aws_lab_validate_offline`, `aws_lab_list`, `aws_docs_and_regional_check`, `aws_waf_tco_advisor`, `aws_cedar_prove_all`, `aws_radar_diff_and_price_drift`, `aws_cfn_dependency_graph`, `aws_redteam_run`, `aws_architecture_advisor`)
  - Discovery registers only the local adapter. Start it from the reviewed project root or installed bundle directory using a dedicated Python environment with the project dependencies already installed. Use a credential-free account and deny outbound access for offline review. The adapter is not a sandbox.
  - RSS requires a repository-relative XML fixture (up to 2 MiB). Child tools receive a temporary home, `PYTHONNOUSERSITE=1`, `PIP_NO_INDEX=1`, no inherited credentials, a 60-second timeout, and a 2 MiB stdout limit. In-process tool dispatch redirects stdout to stderr so JSON-RPC stdout stays pure. SDK shape inspection reads the installed botocore models.
  - **Optional External MCP Policy (`policies/mcp_external_profiles.json`):** External Knowledge, Pricing, and IaC servers are excluded from `.mcp.json` and ship unapproved (`default_enabled: false`, `auto_discover_allowed: false`). Enabling any external server requires explicit user selection and operator approval in a separate restricted profile with exact pinned version and SHA-256 artifact digest (for package-based servers), HTTPS TLS 1.3 and allowlisted destination host, zero implicit runners (`npx`/`uvx`/`bunx`/`pnpx`/`pipx`), zero `@latest` tags, and a credential-free child environment.
  - **Offline Manifest & Bundle Verification (`tools/plugin_verify.py`):** Run `python tools/plugin_verify.py verify-manifests` to validate plugin/marketplace/MCP schemas and external policy defaults, `python tools/plugin_verify.py package-bundle --out <archive.tar.gz>` to build a deterministic `.tar.gz` bundle archive with per-file SHA-256 digests (`BUNDLE_SHA256SUMS.json`), `python tools/plugin_verify.py verify-bundle` to package, digest-verify, safely extract out-of-tree, and verify stdio MCP + CLI parity from an unrelated working directory, or `python tools/plugin_verify.py validate-external-profile` to test an explicit external selection/approval request. External live host installation verification outside this repository remains an operator step.
  - The standalone CLI and scheduled workflows have separate network behavior. Use live flags only with explicit permission.
- **Automated Weekly AWS Radar (`.github/workflows/aws-radar.yml`):** Runs every Monday at 14:00 UTC (`$0` AWS spend) to pull live AWS What's New Data & AI announcements, `radar-diff`, and `price-drift --live-index`, syncing a single pinned Radar Digest GitHub Issue.

## 3. Automated Skill Evals (`tests/test_skills_plugins_and_evals.py`)

CI validates all 7 skills on every push:
- `agentskills.io` frontmatter limits (`name <= 64`, `description <= 1024`, lean `SKILL.md <= 250 lines`, third-person trigger + non-trigger clauses).
- Shallow 1-level-deep `references/*.md` link integrity (zero broken paths, zero em/en-dashes).
- **Selection Evals (`.agents/skills/evals.json`):** Verifies trigger descriptions disambiguate `should_trigger` vs `should_not_trigger` queries across all 7 skills.
- **Execution Evals:** Executes every skill's backing CLI tool and verifies all 13 MCP tools over live stdio JSON-RPC 2.0.
