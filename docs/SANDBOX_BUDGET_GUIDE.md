# Live Sandbox Budget Guide (10-Min Smoke vs 1-Hour Demo vs 1-Day Workshop)

> **Pricing Snapshot:** `2026-12-25` (`us-west-2`, public on-demand AWS list prices, **no AWS Free Tier assumed**, conservative 3x agent token-amplification headroom included). All numbers are unmeasured pre-deploy estimates to help you set safe AWS Budgets caps before running any live sandbox deployment.

## Executive Budget Summary (Curated Packs)

| Budget Pack | Labs | Quick Smoke (~10 min) | 1-Hour Live Demo | 1-Day Workshop (24h) | Suggested AWS Budget Cap |
| --- | ---: | ---: | ---: | ---: | ---: |
| **Pack A: Issue #1 Live Qualification (agentcore)** | 1 | `$0.02` | `$0.12` | `$0.41` | **`$1.00`** |
| **Pack B: Top 5 Flagship Dec-2026 Pilot Pack** | 5 | `$0.12` | `$0.57` | `$2.73` | **`$4.50`** |
| **Pack C: Complete 23-Lab Portfolio** | 23 | `$0.42` | `$3.17` | `$11.77` | **`$18.00`** |

### Key FinOps Takeaways Before You Deploy Anything Live

- **22 of 23 labs have `$0.00/hr` idle compute burn** (strictly pay-per-request serverless; zero NAT Gateways, zero OpenSearch OCUs, zero provisioned RDS/Redshift/EKS nodes).
- **1 lab has an active hourly clock (`dsql-cdc-iceberg-stream`):** Amazon Kinesis Data Streams `ON_DEMAND` bills `$0.04/stream-hour` (`$0.96/24h`) while active. Run `destroy.py` immediately after your demo.
- **2 labs have higher per-call floors during interactive demos:**
  - **Clean Rooms labs (`clean-rooms-privacy-analytics`, `clean-rooms-ml-id-mapping`):** 32-CRPU x 60s minimum query floor = `$0.032/query` (`~$0.35-$0.50` for 10 live SQL queries).
  - **Bedrock Data Automation (`bedrock-data-automation`):** `$0.04/document page` custom extraction (`~$0.47` for 10 pages, `~$1.73` for 40 pages).
- **Always destroy cleanly:** Every lab ships `scripts/destroy.py` (which empties S3 buckets automatically before `delete-stack`) and `verify_clean` checks so your post-demo ongoing bill returns to **`$0.00/day`**.

## Per-Lab Live Sandbox Budget Matrix (All 23 Labs)

| # | Lab | Quick Smoke (~10m) | 1-Hour Demo | 1-Day Workshop (24h) | 24h Idle Clock* | Suggested 1-Day Cap | Demo Volume & Primary Cost Drivers |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | --- |
| 1 | [`agentcore`](../labs/agentcore/README.md) | `$0.0210` | `$0.12` | `$0.41` | `$0.000` | `$1.00` | 40 calls (1h) / 160 calls (1d) (AgentCore microVM active CPU/RAM + Nova Lite agent loop) |
| 2 | [`agentcore-browser-online-eval`](../labs/agentcore-browser-online-eval/README.md) | `$0.0160` | `$0.14` | `$0.50` | `$0.001` | `$1.00` | 40 calls (1h) / 160 calls (1d) (AgentCore sandbox active session vCPU/RAM; AgentCore Evaluator / Online Evaluation) |
| 3 | [`agentcore-code-interpreter`](../labs/agentcore-code-interpreter/README.md) | `$0.0150` | `$0.14` | `$0.49` | `$0.000` | `$1.00` | 40 calls (1h) / 160 calls (1d) (AgentCore sandbox active session vCPU/RAM; AgentCore Evaluator / Online Evaluation) |
| 4 | [`agentcore-gateway-rules-oauth`](../labs/agentcore-gateway-rules-oauth/README.md) | `$0.0030` | `$0.03` | `$0.10` | `$0.000` | `$1.00` | 40 calls (1h) / 160 calls (1d) (Lambda + DynamoDB On-Demand + CloudWatch Logs) |
| 5 | [`agentcore-gateway-traffic-governance`](../labs/agentcore-gateway-traffic-governance/README.md) | `$0.0140` | `$0.11` | `$0.40` | `$0.000` | `$1.00` | 40 calls (1h) / 160 calls (1d) (AgentCore microVM active CPU/RAM + Nova Lite agent loop) |
| 6 | [`agentcore-member-services`](../labs/agentcore-member-services/README.md) | `$0.0365` | `$0.13` | `$0.42` | `$0.001` | `$1.00` | 40 calls (1h) / 160 calls (1d) (AgentCore microVM active CPU/RAM + Nova Lite agent loop) |
| 7 | [`aurora-dsql-ledger`](../labs/aurora-dsql-ledger/README.md) | `$0.0120` | `$0.05` | `$0.16` | `$0.001` | `$1.00` | 40 calls (1h) / 160 calls (1d) (Aurora DSQL DPUs) |
| 8 | [`bedrock-automated-reasoning`](../labs/bedrock-automated-reasoning/README.md) | `$0.0080` | `$0.08` | `$0.28` | `$0.000` | `$1.00` | 40 calls (1h) / 160 calls (1d) (Bedrock Guardrails / Automated Reasoning checks) |
| 9 | [`bedrock-data-automation`](../labs/bedrock-data-automation/README.md) | `$0.0450` | `$0.47` | `$1.75` | `$0.001` | `$3.00` | 10 PDF pages (1h) / 40 PDF pages (1d) (Bedrock Data Automation ($0.04/custom page)) |
| 10 | [`bedrock-flows-orchestration`](../labs/bedrock-flows-orchestration/README.md) | `$0.0050` | `$0.10` | `$0.37` | `$0.000` | `$1.00` | 40 calls (1h) / 160 calls (1d) (Bedrock Guardrails / Automated Reasoning checks; Bedrock Flows node transitions + Nova Lite) |
| 11 | [`bedrock-intelligent-routing`](../labs/bedrock-intelligent-routing/README.md) | `$0.0080` | `$0.08` | `$0.31` | `$0.000` | `$1.00` | 40 calls (1h) / 160 calls (1d) (Routed Nova Lite/Pro tokens) |
| 12 | [`bedrock-kb-s3vectors`](../labs/bedrock-kb-s3vectors/README.md) | `$0.0100` | `$0.09` | `$0.33` | `$0.001` | `$1.00` | 40 calls (1h) / 160 calls (1d) (Bedrock Guardrails / Automated Reasoning checks; S3 Vectors query + Titan Embed v2) |
| 13 | [`clean-rooms-ml-id-mapping`](../labs/clean-rooms-ml-id-mapping/README.md) | `$0.0490` | `$0.56` | `$1.85` | `$0.001` | `$3.00` | 10 SQL queries (1h) / 35 SQL queries (1d) (Clean Rooms 32-CRPU 60s floor ($0.032/query); Clean Rooms ML audience scoring) |
| 14 | [`clean-rooms-privacy-analytics`](../labs/clean-rooms-privacy-analytics/README.md) | `$0.0410` | `$0.40` | `$1.28` | `$0.000` | `$2.00` | 10 SQL queries (1h) / 35 SQL queries (1d) (Clean Rooms 32-CRPU 60s floor ($0.032/query)) |
| 15 | [`datazone-unified-governance`](../labs/datazone-unified-governance/README.md) | `$0.0060` | `$0.04` | `$0.14` | `$0.001` | `$1.00` | 40 calls (1h) / 160 calls (1d) (DataZone V2 catalog API calls) |
| 16 | [`dsql-cdc-iceberg-stream`](../labs/dsql-cdc-iceberg-stream/README.md) | `$0.0500` | `$0.13` | `$1.15` | **`$0.96`** | `$2.00` | 40 calls (1h) / 160 calls (1d) (Aurora DSQL DPUs; Kinesis ON_DEMAND ($0.04/hr clock until destroyed)) |
| 17 | [`entity-resolution-patient-dedup`](../labs/entity-resolution-patient-dedup/README.md) | `$0.0090` | `$0.07` | `$0.25` | `$0.001` | `$1.00` | 40 calls (1h) / 160 calls (1d) (Entity Resolution ($0.25/1k records)) |
| 18 | [`lambda-durable-agent`](../labs/lambda-durable-agent/README.md) | `$0.0040` | `$0.02` | `$0.08` | `$0.000` | `$1.00` | 40 calls (1h) / 160 calls (1d) (Lambda + DynamoDB On-Demand + CloudWatch Logs) |
| 19 | [`regulated-claims-copilot`](../labs/regulated-claims-copilot/README.md) | `$0.0385` | `$0.21` | `$0.73` | `$0.001` | `$1.50` | 40 calls (1h) / 160 calls (1d) (AgentCore microVM active CPU/RAM + Nova Lite agent loop; Bedrock Guardrails / Automated Reasoning checks) |
| 20 | [`s3-metadata-governance`](../labs/s3-metadata-governance/README.md) | `$0.0060` | `$0.03` | `$0.12` | `$0.001` | `$1.00` | 40 calls (1h) / 160 calls (1d) (Athena pruned queries (100 MB cutoff)) |
| 21 | [`s3-tables-lakehouse`](../labs/s3-tables-lakehouse/README.md) | `$0.0050` | `$0.03` | `$0.12` | `$0.001` | `$1.00` | 40 calls (1h) / 160 calls (1d) (Athena pruned queries (100 MB cutoff)) |
| 22 | [`s3-vectors-rag`](../labs/s3-vectors-rag/README.md) | `$0.0060` | `$0.04` | `$0.13` | `$0.000` | `$1.00` | 40 calls (1h) / 160 calls (1d) (S3 Vectors query + Titan Embed v2) |
| 23 | [`strands-agentcore-lakehouse`](../labs/strands-agentcore-lakehouse/README.md) | `$0.0150` | `$0.11` | `$0.40` | `$0.001` | `$1.00` | 40 calls (1h) / 160 calls (1d) (AgentCore microVM active CPU/RAM + Nova Lite agent loop) |

*\*24h Idle Clock shows approximate ongoing storage/stream cost if you forget to run `scripts/destroy.py` for 24 hours.*

## Practical Sandbox Budget Guardrails (Recommended Before Live Runs)

1. **Set a hard `$5.00/month` AWS Budgets alert** (email at 50% and 80%) on your dedicated sandbox AWS account.
2. **Start with Pack A (`agentcore`, ~$0.02 smoke / ~$0.10 1-hour demo)** or **Pack B (Top 5 Flagship Pack, ~$0.11 smoke / ~$0.38 1-hour demo / ~$2.10 full 24h workshop)**.
3. **Run `plan.py` first and `destroy.py --redact` last:**
   ```bash
   python labs/<slug>/scripts/plan.py --run-id Demo01
   python labs/<slug>/scripts/deploy.py --run-id Demo01 --sandbox-confirm yes-sandbox --allowed-account-id <12-digit-id>
   python labs/<slug>/scripts/validate.py --run-id Demo01
   python labs/<slug>/scripts/destroy.py --run-id Demo01 --region us-west-2 --redact
   ```
4. **Verify via `tools/budget_planner.py`:** Regenerate this guide anytime with `python tools/budget_planner.py --markdown docs/SANDBOX_BUDGET_GUIDE.md`.
