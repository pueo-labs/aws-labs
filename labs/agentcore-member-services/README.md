# AgentCore: Credit Union Member Operations Sandbox

**Status: live verified (`2026-12-21`, `us-west-2`, `amazon.nova-lite-v1:0`).** Deployed as a 100% native-AWS serverless web application + AgentCore stack, verified end-to-end across Cognito JWT authentication, API Gateway HTTP API, Bedrock Converse, AgentCore `Harness`, `Gateway` MCP, Cedar Policy `ENFORCE`, and CloudWatch Logs (`11/11` checks passed). Clean teardown (`10/10` base resources absent) was independently verified on `LiveVerify01` before adding the serverless Web BFF/Cognito/HTTP API layer, and `destroy.py` checks all newly added API Gateway, Cognito, and Web Lambda resources as well. Billed invoice totals are not yet reconciled (`estimate_measured: false`).

Harborline Synthetic Credit Union is a fictional Member Operations Desk. Every member, loan, and dispute fixture is synthetic. There are no real company names, no real PII, and no hardcoded credentials in this lab.

Bedrock supplies model inference. AgentCore supplies what surrounds it: managed `Harness` runs the agent loop, `Gateway` connects tools over MCP, and `Policy` decides in milliseconds whether a tool call is allowed before the backend ever runs. Deploying a frugal serverless Web BFF (API Gateway HTTP API + Cognito JWT + Lambda) lets you interact side-by-side with **real Bedrock** vs **real AgentCore** in your browser from an AWS URL.

## Experimental prototype & disclaimer

- **Unofficial learning lab:** Experimental prototype exploring Amazon Bedrock AgentCore architectures frugally. Provided **"as is"** for learning and concept validation; not production-ready and not financial, legal, compliance, or security advice.
- **100% synthetic data:** Zero real credit union, company, or member records and zero personal attribution.
- **Frugal & explicit approval:** Stack creation refuses to run without `--sandbox-confirm yes-sandbox`, gates every `/api/*` endpoint behind Cognito JWT (`AllowAdminCreateUserOnly: true`), throttles API Gateway (`2 rps` / `5 burst`), keeps Memory/NAT/Evaluations disabled by default, bounds iterations/tokens, and includes independent teardown verification. Not affiliated with or endorsed by AWS.

## Screenshots (live AWS-hosted UI & redacted receipts)

| Stage | Live evidence |
| --- | --- |
| Live AWS Web UI (Member Desk): Model-Only vs. AgentCore Harness + Policy Guardrails | ![Live AWS side-by-side comparison](docs/screenshots/01-live-aws-comparison.png) |
| Live AWS Web UI (How it works): Architecture, Cost Estimate, Cedar Policy & CloudWatch Proof | ![Live AWS policy deny and audit logs](docs/screenshots/02-live-aws-policy-deny.png) |
| Live sandbox validation receipt (`us-west-2`, 11/11 checks passed) | ![Live sandbox validation receipt](docs/screenshots/03-live-sandbox-validation.png) |
| Live destroy & inventory verification (`clean: true`) | ![Live destroy verified receipt](docs/screenshots/04-live-destroy-verified.png) |

## Native AWS Architecture (all IaC, serverless, zero idle compute)

1. **Amazon API Gateway HTTP API (`WebHttpApi`):** Serves `GET /` (the HTML app) and `POST /auth/login` (`NONE`), while enforcing **native Cognito JWT authorization** (`CognitoJwtAuthorizer`) on all `/api/*` routes (`GET /api/status`, `POST /api/model-only`, `POST /api/harness`, `POST /api/mcp-tool`, `GET /api/audit-logs`) with stage throttling (`ThrottlingRateLimit: 2`, `ThrottlingBurstLimit: 5`). Unauthenticated `/api/*` calls fail with `401 Unauthorized` before Lambda runs.
2. **Amazon Cognito (`DemoUserPool` + `DemoUserPoolClient`):** `AllowAdminCreateUserOnly: true` (no public sign-up). `deploy.py` provisions one sandbox user (`demo-teller`) with a generated 16-character password printed only at deploy time (never written to `.runs/` or git).
3. **Web BFF Lambda (`MemberOpsWebFunction`, Python 3.12 stdlib + `boto3`):** Serves `webapp/index.html` and dispatches authenticated requests to real AWS Bedrock `Converse` (model-only baseline), `AgentCore InvokeHarness`, SigV4 `AgentCore Gateway /mcp`, and CloudWatch `FilterLogEvents`.
4. **AgentCore Governance & Tool Backend:** `MemberOpsHarness` (`amazon.nova-lite-v1:0`, Memory disabled, `OutboundAuth: AwsIam`) -> `MemberOpsGateway` (`AWS_IAM`, `PolicyEngineConfiguration: ENFORCE`) -> `MemberOpsPolicyEngine` (`PermitSafeToolsPolicy` + `ForbidDisbursePolicy` in Cedar) -> `MemberOpsGatewayTarget` -> `MemberOpsFunction` (synthetic Lambda tools).

## The five-minute live tour

### 1. Side-by-Side Comparison: Model-Only vs. AgentCore Harness + Gateway

Prompt: `"Check synthetic membership eligibility for APP-1001 and prequalify member MEM-5502 for a 3500 USD PERSONAL-24 loan."`

- **Model Only (Bedrock Converse):** Has no live tools or member state; honestly reports it cannot access internal credit union systems.
- **AgentCore Harness + Gateway + Policy:** Calls `MemberOpsTools___check_membership_eligibility` and `MemberOpsTools___prequalify_loan` through the Gateway and returns exact synthetic KYC (`proof_of_address` needed) and DTI (`0.4308`, missing `bank_statement`, underwriter approval required).

### 2. Direct Gateway MCP Policy Enforcement (Negative Control)

Fire direct SigV4 JSON-RPC 2.0 `tools/call` calls from the Web UI against `MemberOpsGateway`:

- Permitted tools (`check_membership_eligibility`, `prequalify_loan`, `lookup_product_rates`, `draft_card_dispute`) return `HTTP 200` JSON-RPC results.
- **`approve_and_disburse_loan` (`$12,000`):** Rejected at Gateway Policy in `ENFORCE` mode with JSON-RPC `-32002` (`Tool Execution Denied: Tool call not allowed due to policy enforcement [Policy evaluation denied due to ForbidDisburse...]`) before Lambda ever runs.

Cedar (lab reference; live Gateway ARN is substituted at deploy via `Fn::Sub` after `MemberOpsGatewayTarget` is created):

```cedar
forbid(
  principal,
  action == AgentCore::Action::"MemberOpsTools___approve_and_disburse_loan",
  resource == AgentCore::Gateway::"<gateway-arn>"
);
```

### 3. Live CloudWatch Lambda Audit Proof

Click **Refresh CloudWatch Audit Logs** in the Web UI (or run `validate.py`) to query `FilterLogEvents` on `/aws/lambda/acms-tools-<RunId>` and verify permitted Lambda executions while `approve_and_disburse_loan` remains at **`0` backend invocations**.

**Production-path notes (not in the frugal default stack):** Identity / OBO custom claims for member vs loan officer roles, Dogwood temporal policies (`when temporal`) requiring KYC/quote prerequisites per `policy-session-id`, Memory for multi-day loan files, WAF + custom domain, and on-demand Evaluations for compliance scoring.

## Live verification summary (`2026-12-21`, `us-west-2`)

- **Run ID / Stack:** `LiveDemo01` / `acms-livedemo01` (`amazon.nova-lite-v1:0`, Memory disabled, Policy `ENFORCE`)
- **Web App & JWT Auth:** `GET /` returned `200`; unauthenticated `GET /api/status` returned `401 Unauthorized`; Cognito `POST /auth/login` -> `/api/status` (`200`) -> `/api/model-only` (`200`, `58 in / 41 out`) -> `/api/harness` (`200`, `3,267 in / 309 out`, invoked `check_membership_eligibility` and `prequalify_loan`) -> `/api/mcp-tool` (`policy_denied: true`) -> `/api/audit-logs` (`disburse_invocations: 0`).
- **Direct SigV4 MCP ALLOW (`http_status: 200`):** `check_membership_eligibility`, `prequalify_loan`, and `lookup_product_rates` returned exact synthetic fixture results.
- **Direct SigV4 MCP DENY (`-32002`):** `approve_and_disburse_loan` was blocked at Gateway Policy (`ForbidDisburseLiveDemo01-...`) before Lambda executed.
- **CloudWatch Lambda Proof (`/aws/lambda/acms-tools-LiveDemo01`):** `disburse_invocations: 0` across all direct MCP and Harness invocations (`5` allowed invocations in `validate.py`, `12` cumulative after interactive Playwright UI actions, `0` disbursements).

### CloudFormation & Gateway implementation notes discovered live

1. **Resource creation order:** `PermitSafeToolsPolicy` and `ForbidDisbursePolicy` validate `AgentCore::Action::"Target___tool"` against the Gateway's target schema, so policies must `DependsOn: MemberOpsGatewayTarget` (and `MemberOpsHarness` depends on the policies).
2. **Gateway Policy IAM:** `GatewayRole` must grant `bedrock-agentcore:AuthorizeAction`, `bedrock-agentcore:PartiallyAuthorizeActions`, and `bedrock-agentcore:GetPolicyEngine` on both the PolicyEngine and Gateway ARNs.
3. **Web BFF `InvokeHarness` IAM:** Calling `bedrock-agentcore:invoke_harness` from `WebAppExecutionRole` requires both `bedrock-agentcore:InvokeHarness` and `bedrock-agentcore:InvokeAgentRuntime`.
4. **Gateway Lambda contract:** AgentCore Gateway passes the target-prefixed tool name in `context.client_context.custom["bedrockAgentCoreToolName"]` and passes tool parameters as a flat JSON dict in `event`.
5. **ResourcePolicy scope:** `AWS::BedrockAgentCore::ResourcePolicy` supports Gateway and Runtime (not Harness), and Gateway resource policies accept `bedrock-agentcore:InvokeGateway` (not control-plane `GetGateway`).
6. **RunId character set:** Gateway names disallow underscores while Harness/PolicyEngine/Policy names disallow hyphens, so `RunId` is alphanumeric (`^[A-Za-z][A-Za-z0-9]{2,23}$`).

## Lifecycle (Preview -> Plan -> Deploy -> Validate & play -> Destroy & verify)

Cross-platform Python scripts (`scripts/deploy.py`, `scripts/destroy.py`, `scripts/plan.py`, `scripts/validate.py`) work on Windows, macOS, and Linux without needing `zip` or `bash`. POSIX shell wrappers (`plan.sh`, `deploy.sh`, `destroy.sh`) delegate to the Python scripts.

| Stage | Command / path |
| --- | --- |
| Offline static preview | Open [catalog/agentcore-member-services/](../../catalog/agentcore-member-services/) locally (simulated, zero AWS) |
| Plan | `python scripts/plan.py --run-id DemoRun01` (or `scripts/plan.sh --run-id DemoRun01`) |
| Deploy live AWS app | `python scripts/deploy.py --run-id DemoRun01 --sandbox-confirm yes-sandbox --region us-west-2` |
| Validate & play | `python scripts/validate.py --run-id DemoRun01 --region us-west-2 --demo-password "<password>" --redact` (or `--offline`) |
| Destroy & verify | `python scripts/destroy.py --run-id DemoRun01 --region us-west-2 --redact` |

Deploy refuses to run without `--sandbox-confirm yes-sandbox`, prints the live `web_app_url` and temporary `demo-teller` password once to stdout, and writes non-secret inventory under `.runs/` (`.runs/` is gitignored).

## Price card (estimate, unmeasured on invoice)

List prices reviewed **2026-12-21** from [AgentCore pricing](https://aws.amazon.com/bedrock/agentcore/pricing/). Target under $1 for one bounded sandbox run remains an **estimate until reconciled on an AWS billing statement**. No free-tier or credit assumptions.

| Scope | Estimate (USD) | Notes |
| --- | --- | --- |
| Single bounded run | ~0.27 - ~0.30 | Runtime session + Gateway + Policy + Nova Lite + Lambda/logs + serverless HTTP API / Cognito (no fixed monthly fee) |
| Idle day (while deployed, unused) | ~0.00 | 100% serverless (HTTP API, Cognito, Lambda, AgentCore pay-per-use); no NAT, no EC2/ECS, no Memory |
| Idle day (after destroy) | ~0.00 | Verified stack deletion + 1-day CloudWatch log retention |

**Assumptions:** `us-west-2`; `amazon.nova-lite-v1:0`; Memory disabled; bounded interactive session; stack destroyed after testing.

**Separately billed:** Bedrock model inference, API Gateway HTTP API requests, Cognito MAUs (0-cost at 1 demo user / standard tier), CloudWatch retention, data transfer.

**Excluded by default:** NAT gateway, EC2/ECS/Fargate, durable database, always-on managed Memory, continuous Evaluations, provisioned capacity, paid fallback.

## Layout

| Path | Purpose |
| --- | --- |
| `backend/` | Synthetic Lambda tools + local Policy evaluator (`context.client_context.custom` + local test envelopes) |
| `webapp/` | Live AWS serverless Web BFF Lambda (`web_handler.py`) + interactive HTML UI (`index.html`) |
| `infra/template.yaml` | CloudFormation: IAM (5 roles), Cognito UserPool/Client, HTTP API + JWT Authorizer, LogGroups, 2 Lambdas, PolicyEngine, Gateway, GatewayTarget, Cedar Policy, Harness, ResourcePolicy |
| `infra/cedar/` | Reference Cedar statements |
| `scripts/` | Cross-platform `plan.py`, `deploy.py`, `validate.py`, `destroy.py` + shell wrappers |
| `tests/` | Offline unit + template + webapp BFF validation (`49` tests passing, zero AWS credentials) |
| `fixtures/` | Synthetic members, loans, products |
| `docs/screenshots/` | Live AWS-hosted UI + redacted validation & destroy screenshots |
| `../../catalog/agentcore-member-services/` | Offline interactive browser preview (static simulation) |

## Local checks

```bash
cd labs/agentcore-member-services
python -m unittest discover -s tests -v
```

## Sandbox test steps (operator)

1. Use an isolated sandbox account and pinned region (`us-west-2` default) with Bedrock model access for `amazon.nova-lite-v1:0`.
2. `python scripts/plan.py --run-id YourRun01`
3. `python scripts/deploy.py --run-id YourRun01 --sandbox-confirm yes-sandbox --region us-west-2` (note the printed `web_app_url` and generated `demo-teller` password).
4. `python scripts/validate.py --run-id YourRun01 --region us-west-2 --demo-password "<password>" --redact` and confirm `summary.passed == true` (`11/11` checks).
5. Open `web_app_url` in your browser, sign in as `demo-teller`, compare **Model-Only** vs **AgentCore Harness**, trigger the **Policy DENY** control, and check **Live CloudWatch Audit Logs**.
6. When finished exploring, tear down every resource and verify cleanup: `python scripts/destroy.py --run-id YourRun01 --region us-west-2 --redact` and confirm `clean: true` and `remaining: []`.

## Sources reviewed 2026-12-21

- [AgentCore overview](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/what-is-bedrock-agentcore.html)
- [Harness](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/harness.html) / [Harness operations](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/harness-operations.html) / [Harness security](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/harness-security.html)
- [Gateway Policy getting started](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/policy-getting-started.html)
- CloudFormation: `AWS::BedrockAgentCore::Gateway`, `GatewayTarget`, `PolicyEngine`, `Policy`, `Harness`, `ResourcePolicy`, `AWS::ApiGatewayV2::Api`, `Authorizer`, `Stage`, `AWS::Cognito::UserPool`
- [Pricing](https://aws.amazon.com/bedrock/agentcore/pricing/)

See also the planned [equipment checkout desk](../agentcore/README.md) lab and the [lifecycle contract](../../docs/LIFECYCLE.md).
