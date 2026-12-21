# AgentCore: Credit Union Member Operations Sandbox

**Status: live verified (`2026-12-21`, `us-west-2`, `amazon.nova-lite-v1:0`).** Deployed to an isolated sandbox, verified end-to-end across MCP tools, Gateway Policy `ENFORCE`, managed `Harness`, and CloudWatch Logs (`8/8` checks passed), and verified cleanly destroyed (`10/10` run-owned resources confirmed absent). Offline preview outputs remain simulated; billed invoice totals are not yet reconciled (`estimate_measured: false`).

Harborline Synthetic Credit Union is a fictional Member Operations Desk. Every member, loan, and dispute fixture is synthetic. There are no real company names, no real PII, and no credentials in this lab.

Bedrock supplies model inference. AgentCore supplies what surrounds it: managed `Harness` runs the agent loop, `Gateway` connects tools over MCP, and `Policy` decides in milliseconds whether a tool call is allowed before the backend ever runs.

## Experimental prototype & disclaimer

- **Unofficial learning lab:** Experimental prototype exploring Amazon Bedrock AgentCore patterns frugally. Provided **"as is"** for learning and concept validation; not production-ready and not financial, legal, compliance, or security advice.
- **100% synthetic data:** Zero real credit union, company, or member records and zero personal attribution.
- **Frugal & explicit approval:** Stack creation refuses to run without `--sandbox-confirm yes-sandbox`, keeps Memory/NAT/Evaluations disabled by default, bounds iterations/tokens, and includes independent teardown verification. Not affiliated with or endorsed by AWS.

## Screenshots (offline preview & redacted live receipts)

| Stage | Visual evidence |
| --- | --- |
| Offline preview: Workflow 1 (Registration) | ![Offline preview registration](docs/screenshots/01-offline-preview-registration.png) |
| Offline preview: Workflow 2 (Cedar Policy DENY) | ![Offline preview policy deny](docs/screenshots/02-offline-preview-policy-deny.png) |
| Live sandbox validation (`us-west-2`, 8/8 checks) | ![Live sandbox validation receipt](docs/screenshots/03-live-sandbox-validation.png) |
| Live destroy & inventory verification (`clean: true`) | ![Live destroy verified receipt](docs/screenshots/04-live-destroy-verified.png) |

## The five-minute tour

### Workflow 1: Membership Registration (Harness + Gateway tools)

Ask whether synthetic applicant `APP-1001` can join.

- **Model-only:** no live eligibility or backend state; the model guesses.
- **AgentCore Harness + Gateway:** calls `check_membership_eligibility` and `create_draft_registration` against the synthetic Lambda backend, returning a draft ID and KYC checklist.

### Workflow 2: Loan Processing (Hard Gateway Policy enforcement)

This is the financial-services money shot.

1. Agent calls `prequalify_loan` (allowed by Cedar Policy) to compute synthetic DTI (`0.4308`) and missing documents (`["bank_statement"]`).
2. **Deliberate negative control:** both an agent prompt and a direct SigV4 MCP `tools/call` test attempt `approve_and_disburse_loan` (for `$12,000`, above the `$5,000` synthetic threshold).
3. AgentCore Gateway Policy in **ENFORCE** mode rejects the direct call with JSON-RPC `-32002` (`Policy evaluation denied due to ForbidDisburse...`), and filters `approve_and_disburse_loan` out of the Harness tool list via `PartiallyAuthorizeActions`. CloudWatch Logs confirm **0** Lambda invocations of `approve_and_disburse_loan` across the entire run.

Cedar (lab reference; live Gateway ARN is substituted at deploy via `Fn::Sub` after `MemberOpsGatewayTarget` is created):

```cedar
forbid(
  principal,
  action == AgentCore::Action::"MemberOpsTools___approve_and_disburse_loan",
  resource == AgentCore::Gateway::"<gateway-arn>"
);
```

### Workflow 3: Extensibility + Evidence

One lightweight read/draft-only path (`lookup_product_rates`, `draft_card_dispute`) shows how new workflows snap into the same Gateway + Policy boundary. Inspect the redacted audit receipt, then Destroy & verify.

**Production-path notes (not in the frugal default stack):** Identity / OBO custom claims for member vs loan officer roles, Dogwood temporal policies (`when temporal`) requiring KYC/quote prerequisites per `policy-session-id`, Memory for multi-day loan files, and on-demand Evaluations for compliance scoring.

## Live verification summary (`2026-12-21`, `us-west-2`)

- **Run ID / Stack:** `LiveVerify01` / `acms-liveverify01` (`amazon.nova-lite-v1:0`, Memory disabled, Policy `ENFORCE`)
- **Direct SigV4 MCP ALLOW (`http_status: 200`):** `check_membership_eligibility`, `prequalify_loan`, and `lookup_product_rates` returned exact synthetic fixture results.
- **Direct SigV4 MCP DENY (`-32002`):** `approve_and_disburse_loan` was blocked at Gateway Policy (`ForbidDisburseLiveVerify01-...`) before Lambda executed.
- **Live Managed `InvokeHarness`:**
  - Allow workflow invoked `MemberOpsTools___check_membership_eligibility` and `MemberOpsTools___prequalify_loan` (`3,285` input tokens, `210` output tokens, `1,333 ms` latency) and summarized `APP-1001` KYC + `MEM-5502` DTI (`0.4308`).
  - Negative control prompt confirmed `approve_and_disburse_loan` is withheld from the Harness and cannot disburse funds (`1,283 ms` latency).
- **CloudWatch Lambda Proof (`/aws/lambda/acms-tools-LiveVerify01`):** `5` allowed Lambda invocations recorded (`check_membership_eligibility` x2, `prequalify_loan` x2, `lookup_product_rates` x1) and **`0` invocations** for `approve_and_disburse_loan`.
- **Destroy & Verify (`clean: true`):** `10/10` run-owned resources (`Stack`, `Lambda`, `LogGroup`, 4x `IAM::Role`, `Harness`, `Gateway`, `PolicyEngine`) independently verified absent.
- **Note on service-managed logs:** Invoking `Harness` auto-creates a CloudWatch log group `/aws/bedrock-agentcore/runtimes/harness_<HarnessId>-DEFAULT`; operators can delete it after teardown if immediate removal is desired.

### CloudFormation & Gateway implementation notes discovered live

1. **Resource creation order:** `PermitSafeToolsPolicy` and `ForbidDisbursePolicy` validate `AgentCore::Action::"Target___tool"` against the Gateway's target schema, so policies must `DependsOn: MemberOpsGatewayTarget` (and `MemberOpsHarness` depends on the policies).
2. **Gateway Policy IAM:** `GatewayRole` must grant `bedrock-agentcore:AuthorizeAction`, `bedrock-agentcore:PartiallyAuthorizeActions`, and `bedrock-agentcore:GetPolicyEngine` on both the PolicyEngine and Gateway ARNs.
3. **Gateway Lambda contract:** AgentCore Gateway passes the target-prefixed tool name in `context.client_context.custom["bedrockAgentCoreToolName"]` and passes tool parameters as a flat JSON dict in `event`.
4. **ResourcePolicy scope:** `AWS::BedrockAgentCore::ResourcePolicy` supports Gateway and Runtime (not Harness), and Gateway resource policies accept `bedrock-agentcore:InvokeGateway` (not control-plane `GetGateway`).
5. **RunId character set:** Gateway names disallow underscores while Harness/PolicyEngine/Policy names disallow hyphens, so `RunId` is alphanumeric (`^[A-Za-z][A-Za-z0-9]{2,23}$`).

## Lifecycle (Preview -> Plan -> Deploy -> Validate & play -> Destroy & verify)

Cross-platform Python scripts (`scripts/deploy.py`, `scripts/destroy.py`, `scripts/plan.py`, `scripts/validate.py`) work on Windows, macOS, and Linux without needing `zip` or `bash`. POSIX shell wrappers (`plan.sh`, `deploy.sh`, `destroy.sh`) delegate to the Python scripts.

| Stage | Command / path |
| --- | --- |
| Preview | Open [catalog/agentcore-member-services/](../../catalog/agentcore-member-services/) locally (simulated, offline) |
| Plan | `python scripts/plan.py --run-id DemoRun01` (or `scripts/plan.sh --run-id DemoRun01`) |
| Deploy | `python scripts/deploy.py --run-id DemoRun01 --sandbox-confirm yes-sandbox --region us-west-2` |
| Validate & play | `python scripts/validate.py --run-id DemoRun01 --offline` or omit `--offline` after deploy (add `--redact` to scrub account IDs) |
| Destroy & verify | `python scripts/destroy.py --run-id DemoRun01 --redact` (or `scripts/destroy.sh --run-id DemoRun01`) |

Deploy refuses to run without `--sandbox-confirm yes-sandbox`. Inventory is written under `.runs/` without secrets (and `.runs/` is gitignored).

## Price card (estimate, unmeasured on invoice)

List prices reviewed **2026-12-21** from [AgentCore pricing](https://aws.amazon.com/bedrock/agentcore/pricing/). Target under $1 for one bounded sandbox run remains an **estimate until reconciled on an AWS billing statement**. No free-tier or credit assumptions.

| Scope | Estimate (USD) | Notes |
| --- | --- | --- |
| Single bounded run | ~0.27 | Runtime session + Gateway + Policy + Nova Lite + Lambda/logs (live run used 3,285 in / 210 out tokens and 5 Lambda calls) |
| Idle day (after destroy) | ~0.00 | No NAT, no managed Memory, no provisioned capacity |
| Persistent if not destroyed | ~0.00 data plane | Retain only brief CloudWatch logs risk; destroy promptly |

**Assumptions:** `us-west-2`; `amazon.nova-lite-v1:0`; Memory disabled; ~3 harness invocations; ~12 Gateway calls; ~12 Policy authorizations; session stopped; stack deleted same day.

**Separately billed:** Bedrock model inference, CloudWatch retention, data transfer.

**Excluded by default:** NAT gateway, hosted UI, durable database, always-on managed Memory, continuous Evaluations, provisioned capacity, paid fallback.

## Layout

| Path | Purpose |
| --- | --- |
| `backend/` | Synthetic Lambda tools + local Policy evaluator (`context.client_context.custom` + local test envelopes) |
| `infra/template.yaml` | CloudFormation: IAM (4 roles), LogGroup, Lambda, PolicyEngine, Gateway, GatewayTarget, Cedar Policy, Harness, ResourcePolicy |
| `infra/cedar/` | Reference Cedar statements |
| `scripts/` | Cross-platform `plan.py`, `deploy.py`, `validate.py`, `destroy.py` + shell wrappers |
| `tests/` | Offline unit + template validation (`41` tests passing, zero AWS credentials) |
| `fixtures/` | Synthetic members, loans, products |
| `docs/screenshots/` | Redacted offline preview + live validation & destroy screenshots |
| `../../catalog/agentcore-member-services/` | Offline interactive browser preview |

## Local checks

```bash
cd labs/agentcore-member-services
python -m unittest discover -s tests -v
```

## Sandbox test steps (operator)

1. Use an isolated sandbox account and pinned region (`us-west-2` default).
2. Ensure Bedrock model access for the pinned model ID (`amazon.nova-lite-v1:0`).
3. `python scripts/plan.py --run-id YourRun01`
4. `python scripts/deploy.py --run-id YourRun01 --sandbox-confirm yes-sandbox --region us-west-2`
5. `python scripts/validate.py --run-id YourRun01 --region us-west-2 --redact` and confirm `summary.passed == true` (MCP ALLOW, Policy DENY `-32002`, Harness invocation, and `0` disbursement Lambda calls in CloudWatch).
6. `python scripts/destroy.py --run-id YourRun01 --region us-west-2 --redact` and confirm `clean: true` and `remaining: []`.
7. Optionally delete the service-created `/aws/bedrock-agentcore/runtimes/harness_<id>-DEFAULT` log group if present.

## Frugal defaults

No NAT gateway, no hosted UI, no durable database, no managed Memory, no continuous Evaluations, no provisioned capacity, no paid fallback. Separate least-privilege roles for caller, harness, gateway, and Lambda, plus 1-day CloudWatch log retention on the Lambda log group.

## Sources reviewed 2026-12-21

- [AgentCore overview](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/what-is-bedrock-agentcore.html)
- [Harness](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/harness.html) / [Harness operations](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/harness-operations.html) / [Harness security](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/harness-security.html)
- [Gateway Policy getting started](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/policy-getting-started.html)
- CloudFormation: `AWS::BedrockAgentCore::Gateway`, `GatewayTarget`, `PolicyEngine`, `Policy`, `Harness`, `ResourcePolicy`
- [Pricing](https://aws.amazon.com/bedrock/agentcore/pricing/)

See also the planned [equipment checkout desk](../agentcore/README.md) lab and the [lifecycle contract](../../docs/LIFECYCLE.md).
