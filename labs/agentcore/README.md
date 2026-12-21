# AgentCore: the equipment checkout desk

**Planned.** No AWS resources have been deployed or live-tested for this lab.

Bedrock supplies model inference. AgentCore supplies what surrounds it: managed Harness runs the agent loop on Runtime, Gateway connects tools, and Policy decides whether a tool call is allowed. The same model, with and without the surroundings, makes this a useful comparison.

## The five-minute tour

1. **Same model, different capabilities.** Ask whether a fake field recorder is available. A model-only call has no inventory. A Harness with Gateway calls the lookup tool and reports the fixture's stock.
2. **The model cannot authorize itself.** Reserve one approved item and attempt a restricted item. A direct signed tool test also exercises the denied case, whether or not the model attempts the call. Check Gateway policy in enforcement mode and independently verify expected backend effects, including no restricted write. Use one real app authorization rule, not keyword-based refusal.
3. **See the evidence, then remove it.** Inspect the model/tool outcomes and policy decision, stop the session, delete the stack, and verify the run inventory. Provide a minimal labeled receipt; native CloudWatch traces are optional when the account already supports them.

The offline catalog will simulate all three beats and clearly label them. The live baseline is one pinned region/model, a managed Harness, one Gateway/Policy and a tiny synthetic tool backend. Use separate caller, Runtime and target permissions. Explicitly allow only the two named tools, pin invocation settings, disable managed Memory and verify it, and leave CloudWatch Transaction Search settings unchanged. Bound input size, iterations, output, invocation count, and session lifetime independently. Record input/output usage; a token limit is not a dollar cap.

**Default estimate target:** under $1 for one bounded sandbox run, before credits. Not measured. Do not present it as free. Do not use memory, browser, web search, external connectors, paid fallback, or continuous evaluation in this stack.

**Optional after the base:** short- vs long-term Memory, code-based evaluation, delegated identity and temporal checkout prerequisites, one Rust custom Runtime, and isolated Browser / Code Interpreter exercises. Each gets separate prerequisites, cost, validation and cleanup. The basic IAM Harness path does not propagate human caller identity into downstream tools, and temporal Gateway history needs an explicit policy-session identifier.

**Reuse:** the policy boundary, actor roles, gateway target and tests should transfer to a real integration. The toy inventory, fixed fixture and disposable lifecycle do not. A production integration must map end-user identity and approvals, review permissions, and decide its own retention and operational limits.

Sources reviewed 2026-12-21: [AgentCore overview](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/what-is-bedrock-agentcore.html), [Harness operations](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/harness-operations.html), [Harness memory](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/harness-memory.html), [Harness security](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/harness-security.html), [Gateway Policy](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/use-gateway-with-policy.html), [pricing](https://aws.amazon.com/bedrock/agentcore/pricing/).
