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
