# AgentCore Code Interpreter & Evaluator: Sandboxed Retail Forecast Analytics

**Status: offline validated (`2026-12-24`, zero AWS spend).**

**Industry scenario:** Cinder & Pine Synthetic Retail (Retail Merchandising & Demand Forecasting). Runs isolated Python safety-stock math in `AWS::BedrockAgentCore::CodeInterpreterCustom` (`NetworkMode: SANDBOX`, zero public internet egress) and grades outputs deterministically with an on-demand `AWS::BedrockAgentCore::Evaluator` (`CodeBased` Lambda rubric).

## Architecture

```mermaid
flowchart LR
  SKU["Synthetic Weekly Demand CSV/JSON"] --> CI["AgentCore CodeInterpreterCustom (NetworkMode: SANDBOX)"]
  CI --> PROP["Computed Safety Stock & Markdown Floor"]
  PROP --> EVAL["AgentCore Evaluator (CodeBased Lambda Rubric)"]
  EVAL -->|"Exact math & >= 35% gross margin"| PASS["Score: 1.0 (PASS)"]
  EVAL -->|"Margin violation or hallucinated ROP"| FAIL["Score: 0.0 (FAIL)"]
```

## Price card (estimate, unmeasured on invoice)

List prices reviewed **2026-12-24** before any free tier or credits.

| Scope | Estimate (USD) | Notes |
| --- | --- | --- |
| Single bounded run | ~0.015 | Short Code Interpreter microVM session (~$0.012) + on-demand CodeBased Evaluator Lambda (~$0.003) |
| Idle day | ~0.00 | Zero continuous online evaluations; sandbox billed only during active execution |
| Persistent charges if not destroyed | ~0.00 | 1-day CloudWatch log retention only |

## Lifecycle commands

```bash
# Dry-run plan + template SHA-256 digest + dated price card ($0 AWS spend)
python labs/agentcore-code-interpreter/scripts/plan.py --run-id Demo01

# Offline validation with positive + negative controls ($0 AWS spend)
python labs/agentcore-code-interpreter/scripts/validate.py --run-id Demo01 --offline

# Live sandbox deploy (explicit approval + 12-digit allowlist required)
python labs/agentcore-code-interpreter/scripts/deploy.py --run-id Demo01 --sandbox-confirm yes-sandbox --allowed-account-id <12-digit-account-id> --region us-west-2

# Live validation against deployed AWS resources
python labs/agentcore-code-interpreter/scripts/validate.py --run-id Demo01 --region us-west-2 --redact

# Verified teardown (unknown or skipped checks never report clean)
python labs/agentcore-code-interpreter/scripts/destroy.py --run-id Demo01 --region us-west-2 --redact
```

## Local checks & interactive preview

- Unit + `cfn-lint --parameters` suite: `pytest labs/agentcore-code-interpreter/tests/test_lab.py -v`
- AWS SDK wire-contract (`botocore.stub.Stubber` + `moto`): `pytest tests/test_aws_sdk_wire_contracts.py -v`
- Offline interactive simulator: open [catalog/workbench.html](../../catalog/workbench.html?lab=agentcore-code-interpreter) (or run `make serve-catalog`)

## Sources reviewed 2026-12-24

- https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/code-interpreter-tool.html
- https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-bedrockagentcore-codeinterpretercustom.html
- https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-bedrockagentcore-evaluator.html
- https://aws.amazon.com/bedrock/agentcore/pricing/
