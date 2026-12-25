# AWS Lambda Durable Functions: Checkpoint-and-Replay Human-in-the-Loop Regulatory Agent

**Status: offline validated (`2026-12-24`, zero AWS spend).**

**Industry scenario:** Helios Synthetic Biopharma (Pharmaceutical Regulatory Operations). Uses native `AWS::Lambda::Function` `DurableConfig` (`ExecutionTimeout: 3600`, `RetentionPeriodInDays: 1`) so an AI agent can draft a regulatory narrative, pause for human medical-director signoff with **$0 idle compute**, and replay safely without ever re-running or double-billing the LLM drafting step.

## Architecture

```mermaid
flowchart LR
  EV["Synthetic Adverse Event"] --> DLF["Lambda Durable Function (DurableConfig: 3600s, 1-day history)"]
  DLF -->|"step 1 (checkpointed once)"| BRK["Amazon Bedrock Nova Lite (Draft Narrative)"]
  DLF -->|"wait (0 idle compute)"| HITL["Human Medical Director Signoff"]
  HITL -->|APPROVED| DDB["DynamoDB On-Demand Regulatory Filing"]
  HITL -->|REJECTED| HALT["HALTED (Filing step never executes)"]
```

## Price card (estimate, unmeasured on invoice)

List prices reviewed **2026-12-24** before any free tier or credits.

| Scope | Estimate (USD) | Notes |
| --- | --- | --- |
| Single bounded run | ~0.004 | Lambda Durable execution + checkpoint transitions (~$0.001) + Nova Lite (~$0.002) + DynamoDB On-Demand (~$0.001) |
| Idle day | ~0.00 | Suspended durable waits incur zero idle compute charges |
| Persistent charges if not destroyed | ~0.0002/day | 1-day durable history retention + minimal DynamoDB item storage |

## Lifecycle commands

```bash
# Dry-run plan + template SHA-256 digest + dated price card ($0 AWS spend)
python labs/lambda-durable-agent/scripts/plan.py --run-id Demo01

# Offline validation with positive + negative controls ($0 AWS spend)
python labs/lambda-durable-agent/scripts/validate.py --run-id Demo01 --offline

# Live sandbox deploy (explicit approval + 12-digit allowlist required)
python labs/lambda-durable-agent/scripts/deploy.py --run-id Demo01 --sandbox-confirm yes-sandbox --allowed-account-id <12-digit-account-id> --region us-west-2

# Live validation against deployed AWS resources
python labs/lambda-durable-agent/scripts/validate.py --run-id Demo01 --region us-west-2 --redact

# Verified teardown (unknown or skipped checks never report clean)
python labs/lambda-durable-agent/scripts/destroy.py --run-id Demo01 --region us-west-2 --redact
```

## Local checks & interactive preview

- Unit + `cfn-lint --parameters` suite: `pytest labs/lambda-durable-agent/tests/test_lab.py -v`
- AWS SDK wire-contract (`botocore.stub.Stubber` + `moto`): `pytest tests/test_aws_sdk_wire_contracts.py -v`
- Offline interactive simulator: open [catalog/workbench.html](../../catalog/workbench.html?lab=lambda-durable-agent) (or run `make serve-catalog`)

## Sources reviewed 2026-12-24

- https://docs.aws.amazon.com/lambda/latest/dg/durable-functions.html
- https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-lambda-function.html
- https://aws.amazon.com/lambda/pricing/
