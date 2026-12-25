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
