# AWS Clean Rooms: Differential Privacy Multi-Party Cohort Overlap Analytics

**Status: offline validated (`2026-12-24`, zero AWS spend).**

**Industry scenario:** Bayside Synthetic Health & Retail Media (Retail Media & Healthcare Cohort Insights). Provisions `AWS::CleanRooms::Collaboration`, `Membership`, `ConfiguredTable`, and a `DIFFERENTIAL_PRIVACY` `PrivacyBudgetTemplate` (`Epsilon: 5`, `UsersNoisePerQuery: 15`) so two organizations measure aggregate campaign overlap without exchanging raw household IDs.

## Architecture

```mermaid
flowchart LR
  S3["S3 Synthetic Cohort Bucket (1-day expiry)"] --> GLUE["Glue Data Catalog"]
  GLUE --> CT["Clean Rooms ConfiguredTable (Aggregation Only)"]
  CT --> COL["Clean Rooms Collaboration + Membership"]
  COL --> DP["Differential Privacy Budget Template (Epsilon=5, Noise=15)"]
  DP -->|"count >= 25 & budget available"| OUT["Noisy Aggregate Count"]
  DP -->|"count < 25 or epsilon exhausted"| BLK["Suppressed / Denied"]
```

## Price card (estimate, unmeasured on invoice)

List prices reviewed **2026-12-24** before any free tier or credits.

| Scope | Estimate (USD) | Notes |
| --- | --- | --- |
| Single bounded run | ~0.04 | Clean Rooms pay-per-query CRPU (~$0.04 for tiny synthetic queries) + Glue/S3 (~$0.001) |
| Idle day | ~0.00 | Clean Rooms collaborations and budget templates incur zero idle hourly fees |
| Persistent charges if not destroyed | ~0.00 | S3 objects expire in 1 day |

## Lifecycle commands

```bash
# Dry-run plan + template SHA-256 digest + dated price card ($0 AWS spend)
python labs/clean-rooms-privacy-analytics/scripts/plan.py --run-id Demo01

# Offline validation with positive + negative controls ($0 AWS spend)
python labs/clean-rooms-privacy-analytics/scripts/validate.py --run-id Demo01 --offline

# Live sandbox deploy (explicit approval + 12-digit allowlist required)
python labs/clean-rooms-privacy-analytics/scripts/deploy.py --run-id Demo01 --sandbox-confirm yes-sandbox --allowed-account-id <12-digit-account-id> --region us-west-2

# Live validation against deployed AWS resources
python labs/clean-rooms-privacy-analytics/scripts/validate.py --run-id Demo01 --region us-west-2 --redact

# Verified teardown (unknown or skipped checks never report clean)
python labs/clean-rooms-privacy-analytics/scripts/destroy.py --run-id Demo01 --region us-west-2 --redact
```

## Local checks & interactive preview

- Unit + `cfn-lint --parameters` suite: `pytest labs/clean-rooms-privacy-analytics/tests/test_lab.py -v`
- AWS SDK wire-contract (`botocore.stub.Stubber` + `moto`): `pytest tests/test_aws_sdk_wire_contracts.py -v`
- Offline interactive simulator: open [catalog/workbench.html](../../catalog/workbench.html?lab=clean-rooms-privacy-analytics) (or run `make serve-catalog`)

## Sources reviewed 2026-12-24

- https://docs.aws.amazon.com/clean-rooms/latest/userguide/differential-privacy.html
- https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-cleanrooms-collaboration.html
- https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-cleanrooms-privacybudgettemplate.html
- https://aws.amazon.com/clean-rooms/pricing/
