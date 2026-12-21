// Explicit conditional forbid above the $5,000 USD auto-approval threshold.
// Gateway Policy ENFORCE evaluates this before the Lambda target runs.

forbid(
  principal,
  action == AgentCore::Action::"MemberOpsTools___approve_and_disburse_loan",
  resource == AgentCore::Gateway::"<gateway-arn>"
) when {
  context.input.requested_amount_usd > 5000
};
