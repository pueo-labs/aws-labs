// Concise written specification for Member Operations Gateway policy equivalence proofs (#9).
// Safe read/draft tools are permitted unconditionally; loan disbursement is permitted
// strictly for whole-dollar amounts in [1, 5000] and denied for 0, negatives, and > 5000.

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
