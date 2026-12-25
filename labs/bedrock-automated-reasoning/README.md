# Bedrock Automated Reasoning Checks: Neuro-Symbolic Insurance Underwriting Verification

**Status: offline validated (`2026-12-24`, zero AWS spend).**

**Industry scenario:** Beacon Synthetic Mutual Insurance (Insurance & Actuarial Underwriting). Verifies LLM-drafted homeowners coverage explanations against formal SMT rules before returning an answer to a policyholder.

## Architecture

```mermaid
flowchart LR
  LLM["LLM Draft Coverage Explanation"] --> GR["Amazon Bedrock Guardrail (ApplyGuardrail)"]
  GR --> AR["Automated Reasoning Policy (Formal SMT Rules R1-R3)"]
  AR -->|"VALID"| OK["Delivered to Policyholder"]
  AR -->|"INVALID (hallucinated flood/deductible promise)"| BLK["GUARDRAIL_INTERVENED (Blocked)"]
  AR -->|"SATISFIABLE (missing premise)"| ASK["Request Missing Rider Fact"]
```

## Positive & Negative Controls

- **Positive control (`VALID`):** Coastal policy without flood rider claiming `flood_covered=false`, `wind_deductible_pct=5` passes all rules.
- **Negative control 1 (`INVALID` on `R00000000001`):** Hallucinated flood coverage when `has_flood_endorsement=false` is mathematically refuted and blocked.
- **Negative control 2 (`INVALID` on `R00000000002` & `R00000000003`):** Promising a `2%` wind deductible on a 22-year-old coastal roof is refuted.
- **Partial-information control (`SATISFIABLE`):** Missing `has_flood_endorsement` triggers `CLARIFICATION_REQUIRED` instead of a silent guess.

## Price card (estimate, unmeasured on invoice)

List prices reviewed **2026-12-24** before any free tier or credits.

| Scope | Estimate (USD) | Notes |
| --- | --- | --- |
| Single bounded run | ~0.008 | Bedrock Guardrail Automated Reasoning text units (~$0.006) + Lambda/Logs (~$0.002) |
| Idle day | ~0.00 | Automated Reasoning Policies and Guardrails have zero hourly idle cost |
| Persistent charges if not destroyed | ~0.00 | No durable storage deployed |

## Lifecycle commands

```bash
# Dry-run plan + template SHA-256 digest + dated price card ($0 AWS spend)
python labs/bedrock-automated-reasoning/scripts/plan.py --run-id Demo01

# Offline validation with positive + negative controls ($0 AWS spend)
python labs/bedrock-automated-reasoning/scripts/validate.py --run-id Demo01 --offline

# Live sandbox deploy (explicit approval + 12-digit allowlist required)
python labs/bedrock-automated-reasoning/scripts/deploy.py --run-id Demo01 --sandbox-confirm yes-sandbox --allowed-account-id <12-digit-account-id> --region us-west-2

# Live validation against deployed AWS resources
python labs/bedrock-automated-reasoning/scripts/validate.py --run-id Demo01 --region us-west-2 --redact

# Verified teardown (unknown or skipped checks never report clean)
python labs/bedrock-automated-reasoning/scripts/destroy.py --run-id Demo01 --region us-west-2 --redact
```

## Local checks & interactive preview

- Unit + `cfn-lint --parameters` suite: `pytest labs/bedrock-automated-reasoning/tests/test_lab.py -v`
- AWS SDK wire-contract (`botocore.stub.Stubber` + `moto`): `pytest tests/test_aws_sdk_wire_contracts.py -v`
- Offline interactive simulator: open [catalog/workbench.html](../../catalog/workbench.html?lab=bedrock-automated-reasoning) (or run `make serve-catalog`)

## Sources reviewed 2026-12-24

- https://docs.aws.amazon.com/bedrock/latest/userguide/guardrails-automated-reasoning-checks.html
- https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-bedrock-automatedreasoningpolicy.html
- https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-bedrock-guardrail.html
- https://aws.amazon.com/bedrock/pricing/
