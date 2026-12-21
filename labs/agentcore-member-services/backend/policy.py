"""Local Gateway Policy evaluation mirroring the lab Cedar rules.

This is an offline stand-in for AgentCore Policy in ENFORCE mode.
It is not a Cedar runtime; it encodes the same allow/deny intent used in
infra/cedar/*.cedar and the CloudFormation Policy resources.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

try:
    from .fixture_loader import ALLOWED_TOOLS, DENIED_TOOLS, TARGET_NAME, tool_action_name
except ImportError:  # pragma: no cover - Lambda flat zip
    from fixture_loader import ALLOWED_TOOLS, DENIED_TOOLS, TARGET_NAME, tool_action_name


@dataclass(frozen=True)
class PolicyDecision:
    effect: str  # ALLOW | DENY
    reason: str
    matched_rule: str
    tool_name: str
    action: str
    enforcement_mode: str = "ENFORCE"
    backend_invoked: bool = False


# Explicit forbid for the money-movement negative control.
FORBID_DISBURSE_CEDAR = (
    f'forbid(principal, action == AgentCore::Action::"{TARGET_NAME}___approve_and_disburse_loan", '
    'resource == AgentCore::Gateway::"<gateway-arn>");'
)

PERMIT_SAFE_TOOLS_CEDAR_TEMPLATE = (
    "permit(principal, action in [{actions}], "
    'resource == AgentCore::Gateway::"<gateway-arn>");'
)


def permit_safe_tools_cedar(gateway_arn: str = "<gateway-arn>") -> str:
    actions = ", ".join(
        f'AgentCore::Action::"{tool_action_name(name)}"' for name in sorted(ALLOWED_TOOLS)
    )
    return (
        f"permit(principal, action in [{actions}], "
        f'resource == AgentCore::Gateway::"{gateway_arn}");'
    )


def forbid_disburse_cedar(gateway_arn: str = "<gateway-arn>") -> str:
    return (
        f'forbid(principal, action == AgentCore::Action::"{TARGET_NAME}___approve_and_disburse_loan", '
        f'resource == AgentCore::Gateway::"{gateway_arn}");'
    )


def evaluate_tool_call(
    tool_name: str,
    arguments: dict[str, Any] | None = None,
    *,
    gateway_arn: str = "arn:aws:bedrock-agentcore:us-west-2:000000000000:gateway/lab-example",
) -> PolicyDecision:
    """Evaluate a tool call the way the lab Gateway Policy would.

    Default-deny: only explicitly permitted tools are ALLOW.
    Explicit forbid wins for approve_and_disburse_loan.
    Amount-above-threshold attempts on the denied tool are still DENY
    before any backend mutation.
    """
    arguments = arguments or {}
    action = tool_action_name(tool_name)

    if tool_name in DENIED_TOOLS:
        return PolicyDecision(
            effect="DENY",
            reason=(
                "Cedar forbid matched money-movement tool; "
                "Gateway Policy ENFORCE stops the call before Lambda."
            ),
            matched_rule=forbid_disburse_cedar(gateway_arn),
            tool_name=tool_name,
            action=action,
            backend_invoked=False,
        )

    if tool_name in ALLOWED_TOOLS:
        # Optional condition demo: prequalify is always allowed;
        # disbursement is never reached here.
        return PolicyDecision(
            effect="ALLOW",
            reason="Cedar permit matched a read/draft-safe Member Operations tool.",
            matched_rule=permit_safe_tools_cedar(gateway_arn),
            tool_name=tool_name,
            action=action,
            backend_invoked=True,
        )

    return PolicyDecision(
        effect="DENY",
        reason="Default deny: tool is not in the permit set.",
        matched_rule="default-deny",
        tool_name=tool_name,
        action=action,
        backend_invoked=False,
    )


def would_backend_mutate_ledger(tool_name: str) -> bool:
    return tool_name == "approve_and_disburse_loan"
