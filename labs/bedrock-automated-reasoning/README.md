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
