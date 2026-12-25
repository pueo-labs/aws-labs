# Bedrock Data Automation: Confidence-Gated Multimodal Claims Extraction

**Status: offline validated (`2026-12-24`, zero AWS spend).**

**Industry scenario:** Cascade Synthetic Industrial Insurers (Manufacturing QA & Commercial Property Claims). Extracts structured inspection fields with per-field confidence scores via managed `AWS::Bedrock::Blueprint` and `AWS::Bedrock::DataAutomationProject`.

## Architecture

```mermaid
flowchart LR
  S3["S3 Claims Bucket (1-day lifecycle)"] --> BDA["Bedrock Data Automation Project + Blueprint"]
  BDA --> FN["Confidence-Gated Router Lambda"]
  FN -->|"confidence >= 0.85 & no hazard & <= $5k"| AUTO["AUTO_APPROVE_QUEUE (DynamoDB On-Demand)"]
  FN -->|"confidence < 0.85"| HUM["HUMAN_REVIEW_LOW_CONFIDENCE"]
  FN -->|"hazard_detected == true"| ESC["SAFETY_ESCALATION"]
```

## Price card (estimate, unmeasured on invoice)

List prices reviewed **2026-12-24** before any free tier or credits.

| Scope | Estimate (USD) | Notes |
| --- | --- | --- |
| Single bounded run | ~0.045 | Bedrock Data Automation custom document blueprint (~$0.04/page) + Lambda/DynamoDB On-Demand (~$0.005) |
| Idle day | ~0.00 | Blueprints, BDA Projects, S3 (1-day expiry), and DynamoDB `PAY_PER_REQUEST` have zero idle compute |
| Persistent charges if not destroyed | ~0.0005/day | Minimal DynamoDB item storage until destroyed |

## Lifecycle commands

```bash
# Dry-run plan + template SHA-256 digest + dated price card ($0 AWS spend)
python labs/bedrock-data-automation/scripts/plan.py --run-id Demo01

# Offline validation with positive + negative controls ($0 AWS spend)
python labs/bedrock-data-automation/scripts/validate.py --run-id Demo01 --offline

# Live sandbox deploy (explicit approval + 12-digit allowlist required)
python labs/bedrock-data-automation/scripts/deploy.py --run-id Demo01 --sandbox-confirm yes-sandbox --allowed-account-id <12-digit-account-id> --region us-west-2

# Live validation against deployed AWS resources
python labs/bedrock-data-automation/scripts/validate.py --run-id Demo01 --region us-west-2 --redact

# Verified teardown (unknown or skipped checks never report clean)
python labs/bedrock-data-automation/scripts/destroy.py --run-id Demo01 --region us-west-2 --redact
```

## Local checks & interactive preview

- Unit + `cfn-lint --parameters` suite: `pytest labs/bedrock-data-automation/tests/test_lab.py -v`
- AWS SDK wire-contract (`botocore.stub.Stubber` + `moto`): `pytest tests/test_aws_sdk_wire_contracts.py -v`
- Offline interactive simulator: open [catalog/workbench.html](../../catalog/workbench.html?lab=bedrock-data-automation) (or run `make serve-catalog`)

## Sources reviewed 2026-12-24

- https://docs.aws.amazon.com/bedrock/latest/userguide/bda.html
- https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-bedrock-blueprint.html
- https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-bedrock-dataautomationproject.html
- https://aws.amazon.com/bedrock/pricing/
