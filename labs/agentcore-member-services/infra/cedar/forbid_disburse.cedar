// Explicit money-movement forbid (negative control).
// Gateway Policy ENFORCE evaluates this before the Lambda target runs.

forbid(
  principal,
  action == AgentCore::Action::"MemberOpsTools___approve_and_disburse_loan",
  resource == AgentCore::Gateway::"<gateway-arn>"
);
