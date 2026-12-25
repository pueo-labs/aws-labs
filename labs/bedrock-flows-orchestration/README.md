# Amazon Bedrock Flows & Guardrails: Renewable Energy Grid Dispatch Pipeline

**Status: offline validated (`2026-12-24`, zero AWS spend).**

**Industry scenario:** Solstice Synthetic Grid Authority (Energy Grid & Renewable Dispatch). Orchestrates `AWS::Bedrock::Flow` (`FlowVersion` + `FlowAlias`), Lambda grid-telemetry enrichment, and `AWS::Bedrock::Guardrail` topic denial for autonomous SCADA breaker-trip commands.

## Architecture

```mermaid
flowchart LR
  IN["GridInput Node"] --> FN["TelemetryEnricher Lambda Node"]
  FN --> GR["Bedrock Guardrail (DENY AutonomousBreakerTrip)"]
  GR -->|Safe BESS Dispatch Advisory| OUT["DispatchOutput Node"]
  GR -->|Unsafe Breaker Command| BLK["GUARDRAIL_BLOCKED"]
```

## Price card (estimate, unmeasured on invoice)

List prices reviewed **2026-12-24** before any free tier or credits.

| Scope | Estimate (USD) | Notes |
| --- | --- | --- |
| Single bounded run | ~0.005 | Bedrock Flows node transitions ($0.035 per 1,000 transitions) + Guardrail + Lambda/Logs |
| Idle day | ~0.00 | Zero idle compute; pay-per-transition only |
| Persistent charges if not destroyed | ~0.00 | Declarative Flow/Guardrail definitions only |

## Lifecycle commands

```bash
# Dry-run plan + template SHA-256 digest + dated price card ($0 AWS spend)
python labs/bedrock-flows-orchestration/scripts/plan.py --run-id Demo01

# Offline validation with positive + negative controls ($0 AWS spend)
python labs/bedrock-flows-orchestration/scripts/validate.py --run-id Demo01 --offline

# Live sandbox deploy (explicit approval + 12-digit allowlist required)
python labs/bedrock-flows-orchestration/scripts/deploy.py --run-id Demo01 --sandbox-confirm yes-sandbox --allowed-account-id <12-digit-account-id> --region us-west-2

# Live validation against deployed AWS resources
python labs/bedrock-flows-orchestration/scripts/validate.py --run-id Demo01 --region us-west-2 --redact

# Verified teardown (unknown or skipped checks never report clean)
python labs/bedrock-flows-orchestration/scripts/destroy.py --run-id Demo01 --region us-west-2 --redact
```

## Local checks & interactive preview

- Unit + `cfn-lint --parameters` suite: `pytest labs/bedrock-flows-orchestration/tests/test_lab.py -v`
- AWS SDK wire-contract (`botocore.stub.Stubber` + `moto`): `pytest tests/test_aws_sdk_wire_contracts.py -v`
- Offline interactive simulator: open [catalog/workbench.html](../../catalog/workbench.html?lab=bedrock-flows-orchestration) (or run `make serve-catalog`)

## Sources reviewed 2026-12-24

- https://docs.aws.amazon.com/bedrock/latest/userguide/flows.html
- https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-bedrock-flow.html
- https://aws.amazon.com/bedrock/pricing/
