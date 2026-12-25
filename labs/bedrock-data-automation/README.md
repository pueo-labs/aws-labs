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
