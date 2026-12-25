// Authoritative Cedar specification for labs/agentcore (Equipment Checkout Desk).
// Proved equivalent to inline CloudFormation policies by scripts/prove_policy.py.

permit(
  principal,
  action == AgentCore::Action::"EqDeskTools___lookup_equipment_inventory",
  resource == AgentCore::Gateway::"arn:aws:bedrock-agentcore:us-west-2:123456789012:gateway/eqdesk-gw-Spec01"
);

permit(
  principal,
  action == AgentCore::Action::"EqDeskTools___reserve_equipment",
  resource == AgentCore::Gateway::"arn:aws:bedrock-agentcore:us-west-2:123456789012:gateway/eqdesk-gw-Spec01"
) when {
  context.input.gear_tier == "standard"
};

forbid(
  principal,
  action == AgentCore::Action::"EqDeskTools___reserve_equipment",
  resource == AgentCore::Gateway::"arn:aws:bedrock-agentcore:us-west-2:123456789012:gateway/eqdesk-gw-Spec01"
) when {
  context.input.gear_tier != "standard"
};
