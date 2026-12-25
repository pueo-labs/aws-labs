# Bedrock Intelligent Prompt Routing & Application Inference Profiles: SaaS AI FinOps

**Status: offline validated (`2026-12-24`, zero AWS spend).**

**Industry scenario:** Kestrel Synthetic Support Cloud (B2B SaaS Customer Operations & AI FinOps). Pairs `AWS::Bedrock::IntelligentPromptRouter`, `AWS::Bedrock::Prompt`, and `AWS::Bedrock::ApplicationInferenceProfile` for automatic Nova Lite/Pro cost optimization and per-tenant cost-allocation tags.

## Architecture

```mermaid
flowchart LR
  TKT["Synthetic Support Ticket"] --> PRM["Bedrock Prompt Management (Immutable Version)"]
  PRM --> RTR["Intelligent Prompt Router (Nova Lite <-> Nova Pro)"]
  RTR -->|Simple Triage| LITE["Amazon Nova Lite ($0.06/$0.24 per 1M)"]
  RTR -->|Complex Root Cause| PRO["Amazon Nova Pro ($0.80/$3.20 per 1M)"]
  LITE --> AIP["Application Inference Profile (tenant=synthetic-tenant-alpha cost tag)"]
```

## Price card (estimate, unmeasured on invoice)

List prices reviewed **2026-12-24** before any free tier or credits.

| Scope | Estimate (USD) | Notes |
| --- | --- | --- |
| Single bounded run | ~0.008 | Routed Nova Lite + Nova Pro test prompts (~$0.008); Prompt Management, Prompt Router, and Application Inference Profiles add $0.00 base resource fee |
| Idle day | ~0.00 | Zero idle compute or hourly fees |
| Persistent charges if not destroyed | ~0.00 | Declarative Bedrock control-plane config only |

## Lifecycle commands

```bash
# Dry-run plan + template SHA-256 digest + dated price card ($0 AWS spend)
python labs/bedrock-intelligent-routing/scripts/plan.py --run-id Demo01

# Offline validation with positive + negative controls ($0 AWS spend)
python labs/bedrock-intelligent-routing/scripts/validate.py --run-id Demo01 --offline

# Live sandbox deploy (explicit approval + 12-digit allowlist required)
python labs/bedrock-intelligent-routing/scripts/deploy.py --run-id Demo01 --sandbox-confirm yes-sandbox --allowed-account-id <12-digit-account-id> --region us-west-2

# Live validation against deployed AWS resources
python labs/bedrock-intelligent-routing/scripts/validate.py --run-id Demo01 --region us-west-2 --redact

# Verified teardown (unknown or skipped checks never report clean)
python labs/bedrock-intelligent-routing/scripts/destroy.py --run-id Demo01 --region us-west-2 --redact
```

## Local checks & interactive preview

- Unit + `cfn-lint --parameters` suite: `pytest labs/bedrock-intelligent-routing/tests/test_lab.py -v`
- AWS SDK wire-contract (`botocore.stub.Stubber` + `moto`): `pytest tests/test_aws_sdk_wire_contracts.py -v`
- Offline interactive simulator: open [catalog/workbench.html](../../catalog/workbench.html?lab=bedrock-intelligent-routing) (or run `make serve-catalog`)

## Sources reviewed 2026-12-24

- https://docs.aws.amazon.com/bedrock/latest/userguide/prompt-routing.html
- https://docs.aws.amazon.com/bedrock/latest/userguide/inference-profiles-create.html
- https://docs.aws.amazon.com/bedrock/latest/userguide/prompt-management.html
- https://aws.amazon.com/bedrock/pricing/
