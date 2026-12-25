# Strands Agent on AgentCore Runtime + S3 Tables PutRows: Supply Chain Lakehouse

- **Industry:** Enterprise Supply Chain & Manufacturing (`Atlas Synthetic Manufacturing`)
- **Latest AWS Services:** Amazon Bedrock AgentCore Runtime (`AWS::BedrockAgentCore::Runtime` with Python 3.13 managed code package), AgentCore Gateway + Cedar PolicyEngine (`ENFORCE`), and Amazon S3 Tables (`AWS::S3Tables::Table` with Dec 2026 `s3tables:PutRows` direct streaming ingestion).
- **Evidence Tier:** `offline_validated` (cfn-lint + 12-rule Policy-as-Code + botocore Stubber wire contracts + zero-spend local Strands agent engine).

## Architecture & Enforcement Boundary

1. **Managed AgentCore Runtime:** `SupplyChainRuntime` deploys a Python 3.13 Strands-pattern agent (`supply_agent.py`) with bounded idle/lifetime timeouts (`IdleRuntimeSessionTimeout: 300`, `MaxLifetime: 900`) and zero managed memory.
2. **Cedar Gateway Policy (`ENFORCE`):** Every tool call to `stream_reorder_event` is authorized outside the LLM prompt. Reorders targeting `approved_zone` warehouses (`US-WEST-A`, `EU-CENTRAL-B`) with `quantity <= 500` are permitted; requests targeting `embargoed_zone` or exceeding `500` units are hard-denied (`-32002`).
3. **Direct S3 Tables Streaming (`PutRows`):** Approved reorder records stream directly as JSON rows into the Apache Iceberg `reorder_events` table via `s3tables:PutRows` with automated Iceberg compaction and 24-hour snapshot expiry.

## Zero-Spend Offline Commands

```bash
python labs/strands-agentcore-lakehouse/scripts/plan.py --run-id Demo01
python labs/strands-agentcore-lakehouse/scripts/validate.py --run-id Demo01 --offline
pytest labs/strands-agentcore-lakehouse/tests/test_lab.py -v
```
