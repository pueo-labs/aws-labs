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
