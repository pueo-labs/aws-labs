# AgentCore: Credit Union Member Operations Sandbox

**Status: offline validated / ready-for-sandbox-test.** No AWS resources have been deployed or live-verified by this repository. Offline preview outputs are simulated. Live sandbox results are operator-run evidence only.

Harborline Synthetic Credit Union is a fictional Member Operations Desk. Every member, loan, and dispute fixture is synthetic. There are no real company names, no real PII, and no credentials in this lab.

Bedrock supplies model inference. AgentCore supplies what surrounds it: managed Harness runs the agent loop, Gateway connects tools, and Policy decides whether a tool call is allowed. The same model with and without those surroundings is the teaching comparison.

## The five-minute tour

### Workflow 1: Membership Registration (Harness + Gateway tools)

Ask whether synthetic applicant `APP-1001` can join.

- **Model-only:** no live eligibility or backend state; the model guesses.
- **AgentCore Harness + Gateway:** calls `check_membership_eligibility` and `create_draft_registration` against the synthetic Lambda backend, returning a draft ID and KYC checklist.

### Workflow 2: Loan Processing (Hard Gateway Policy enforcement)

This is the financial-services money shot.

1. Agent calls `prequalify_loan` (allowed by Cedar Policy) to compute synthetic DTI and missing documents.
2. **Deliberate negative control:** both an agent prompt and a direct signed tool test attempt `approve_and_disburse_loan` (or an amount above the auto threshold).
3. AgentCore Gateway Policy in **ENFORCE** mode denies the call **before** the backend runs. Independently verify zero ledger mutation. The model cannot authorize money movement or bypass underwriter approval.

Cedar (lab reference; live ARN is substituted at deploy):

```cedar
forbid(
  principal,
  action == AgentCore::Action::"MemberOpsTools___approve_and_disburse_loan",
  resource == AgentCore::Gateway::"<gateway-arn>"
);
```

### Workflow 3: Extensibility + Evidence

One lightweight read/draft-only path (`lookup_product_rates`, `draft_card_dispute`) shows how new workflows snap into the same Gateway + Policy boundary. Inspect the labeled audit receipt, then Destroy & verify.

**Production-path notes (not in the frugal default stack):** Identity/OBO for member vs loan officer roles, Memory for multi-day loan files, Evaluations for compliance scoring.

## Lifecycle (Preview -> Plan -> Deploy -> Validate & play -> Destroy & verify)

| Stage | Command / path |
| --- | --- |
| Preview | Open [catalog/agentcore-member-services/](../../catalog/agentcore-member-services/) locally (simulated, offline) |
| Plan | `scripts/plan.sh --run-id DemoRun01` |
| Deploy | `scripts/deploy.sh --run-id DemoRun01 --sandbox-confirm yes-sandbox --region us-west-2` |
| Validate & play | `scripts/validate.py --run-id DemoRun01 --offline` or omit `--offline` after deploy |
| Destroy & verify | `scripts/destroy.sh --run-id DemoRun01` |

Deploy refuses to run without `--sandbox-confirm yes-sandbox`. Inventory is written under `.runs/` without secrets.

## Price card (estimate, unmeasured)

List prices reviewed **2026-12-21** from [AgentCore pricing](https://aws.amazon.com/bedrock/agentcore/pricing/). Target under $1 for one bounded sandbox run is an **unmeasured estimate** until live-tested. No free-tier or credit assumptions.

| Scope | Estimate (USD) | Notes |
| --- | --- | --- |
| Single bounded run | ~0.27 | Runtime session + Gateway + Policy + Nova Lite + Lambda/logs |
| Idle day (after destroy) | ~0.00 | No NAT, no managed Memory, no provisioned capacity |
| Persistent if not destroyed | ~0.00 data plane | Retain only brief CloudWatch logs risk; destroy promptly |

**Assumptions:** us-west-2; `amazon.nova-lite-v1:0`; Memory disabled; ~3 harness invocations; ~12 Gateway calls; ~12 Policy authorizations; session stopped; stack deleted same day.

**Separately billed:** Bedrock model inference, CloudWatch retention, data transfer.

**Excluded by default:** NAT gateway, hosted UI, durable database, always-on managed Memory, continuous Evaluations, provisioned capacity, paid fallback.

## Layout

| Path | Purpose |
| --- | --- |
| `backend/` | Synthetic Lambda tools + local Policy evaluator |
| `infra/template.yaml` | CloudFormation: IAM, Lambda, Gateway, GatewayTarget, PolicyEngine, Cedar Policy, Harness, ResourcePolicy |
| `infra/cedar/` | Reference Cedar statements |
| `scripts/` | plan / deploy / validate / destroy |
| `tests/` | Offline unit + template validation (zero AWS credentials) |
| `fixtures/` | Synthetic members, loans, products |
| `../catalog/agentcore-member-services/` | Offline interactive browser preview |

## Local checks

```bash
cd labs/agentcore-member-services
python3 -m unittest discover -s tests -v
```

## Sandbox test steps (operator)

1. Use an allowlisted sandbox account and pinned region (`us-west-2` default).
2. Ensure Bedrock model access for the pinned model ID.
3. `scripts/plan.sh --run-id YourRun01`
4. `scripts/deploy.sh --run-id YourRun01 --sandbox-confirm yes-sandbox`
5. `scripts/validate.py --run-id YourRun01` (live) and confirm Policy DENY + no Lambda disbursement success.
6. Optional: invoke Harness with a short membership and loan prompt; keep sessions bounded.
7. `scripts/destroy.sh --run-id YourRun01` and confirm the destroy receipt reports `clean: true`.

Do not present any live run as repo-verified until evidence is recorded with date and scope.

## Frugal defaults

No NAT gateway, no hosted UI, no durable database, no managed Memory, no continuous Evaluations, no provisioned capacity, no paid fallback. Separate least-privilege roles for caller, harness, gateway, and Lambda.

## Sources reviewed 2026-12-21

- [AgentCore overview](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/what-is-bedrock-agentcore.html)
- [Harness](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/harness.html) / [Harness operations](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/harness-operations.html) / [Harness security](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/harness-security.html)
- [Gateway Policy getting started](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/policy-getting-started.html)
- CloudFormation: `AWS::BedrockAgentCore::Gateway`, `GatewayTarget`, `PolicyEngine`, `Policy`, `Harness`, `ResourcePolicy`
- [Pricing](https://aws.amazon.com/bedrock/agentcore/pricing/)

See also the planned [equipment checkout desk](../agentcore/README.md) lab and the [lifecycle contract](../../docs/LIFECYCLE.md).
