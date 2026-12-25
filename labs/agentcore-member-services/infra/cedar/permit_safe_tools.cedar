// Lab reference Cedar (mirrored in CloudFormation with Fn::Sub for Gateway ARN).
// Default-deny: only safe read/draft tools and auto-disbursement <= $5,000 USD are permitted.
// Action naming: TargetName___tool_name (three underscores).

permit(
  principal,
  action in [
    AgentCore::Action::"MemberOpsTools___check_membership_eligibility",
    AgentCore::Action::"MemberOpsTools___create_draft_registration",
    AgentCore::Action::"MemberOpsTools___prequalify_loan",
    AgentCore::Action::"MemberOpsTools___lookup_product_rates",
    AgentCore::Action::"MemberOpsTools___draft_card_dispute"
  ],
  resource == AgentCore::Gateway::"<gateway-arn>"
);

permit(
  principal,
  action == AgentCore::Action::"MemberOpsTools___approve_and_disburse_loan",
  resource == AgentCore::Gateway::"<gateway-arn>"
) when {
  context.input.requested_amount_usd >= 1 &&
  context.input.requested_amount_usd <= 5000
};
