# AgentCore: Governed Equipment Checkout Desk

**Status: offline validated (`2026-12-24`, zero AWS spend).** CloudFormation IaC, Cedar policy evaluation, offline simulator, unit tests, and the zero-dependency interactive browser preview ([catalog/agentcore/](../../catalog/agentcore/)) are complete and validated locally. No live AWS deployment has been executed yet.

**Industry scenario:** Northwind Synthetic Broadcast Gear Cage (Media Production & Broadcast Operations). 100% fictional synthetic gear and crew fixtures.

Bedrock supplies model inference. AgentCore supplies what surrounds it: managed `Harness` runs the agent loop, `Gateway` connects tools over MCP, and `Policy` evaluates deterministic Cedar rules in `ENFORCE` mode before Lambda executes.

```mermaid
flowchart LR
  C["CallerRole (IAM)"] --> H["AgentCore Harness (Nova Lite, Memory Disabled, AllowedTools pinned)"]
  H -->|SigV4 MCP| G["AgentCore Gateway + Cedar PolicyEngine (ENFORCE)"]
  G -->|"PERMIT lookup & gear_tier == standard"| L["Lambda Tool Backend (synthetic fixtures)"]
  G -->|"FORBID gear_tier != standard (-32002)"| X["Blocked before Lambda runs"]
```

## The five-minute tour

1. **Same model, different capabilities:** Ask whether `REC-204` (Field Audio Recorder Mk4) is in stock. A model-only call has no inventory. Harness + Gateway calls `lookup_equipment_inventory` and reports 3 units available.
2. **The model cannot authorize itself:** Reserve standard item `REC-204` (allowed; stock decrements) and attempt restricted item `CAM-900` (Cinema RAW Aerial Drone Rig). Gateway Cedar Policy denies `gear_tier != "standard"` with JSON-RPC `-32002` before Lambda runs.
3. **See the evidence, then remove it:** Inspect the labeled receipt, delete the stack, and confirm teardown with `clean: true` where any unknown check fails.

## Price card (estimate, unmeasured on invoice)

List prices reviewed **2026-12-24** before any free tier or credits.

| Scope | Estimate (USD) | Notes |
| --- | --- | --- |
| Single bounded run | ~0.021 | AgentCore Runtime (~$0.015) + Gateway (~$0.001) + Policy (~$0.001) + Nova Lite (~$0.002) + Lambda/Logs (~$0.002) |
| Idle day | ~0.00 | 100% pay-per-use serverless; no DB, no hosted UI, no NAT, no managed Memory |
| Persistent charges if not destroyed | ~0.00 | 1-day CloudWatch log retention only |

## Lifecycle & qualification commands

```bash
# Zero-AWS-spend offline qualification (Cedar proof, 1-touch bounded runner, unit & stub-teardown tests)
python labs/agentcore/scripts/prove_policy.py
python labs/agentcore/scripts/run.py --run-id EqDemo01 --offline
pytest labs/agentcore/tests/ -v

# Individual stages (live deploy/run requires separate operator authorization & allowlisted sandbox account)
python labs/agentcore/scripts/plan.py --run-id EqDemo01
python labs/agentcore/scripts/validate.py --run-id EqDemo01 --offline
python labs/agentcore/scripts/deploy.py --run-id EqDemo01 --sandbox-confirm yes-sandbox --allowed-account-id <12-digit-id> --caller-principal-arn <iam-arn>
python labs/agentcore/scripts/destroy.py --run-id EqDemo01 --region us-west-2 --redact
python labs/agentcore/scripts/verify_clean.py --run-id EqDemo01 --region us-west-2 --redact
```

Sources reviewed 2026-12-24: [AgentCore overview](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/what-is-bedrock-agentcore.html), [Harness operations](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/harness-operations.html), [Gateway Policy](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/use-gateway-with-policy.html), [pricing](https://aws.amazon.com/bedrock/agentcore/pricing/).
