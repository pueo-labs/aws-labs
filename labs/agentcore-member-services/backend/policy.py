"""Local Gateway Policy evaluation mirroring the lab Cedar rules.

This is an offline stand-in for AgentCore Policy in ENFORCE mode.
It encodes the same allow/deny threshold intent used in infra/cedar/*.cedar
and the CloudFormation Policy resources (<= $5,000 auto-disburse, > $5,000 forbid).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

try:
    from .fixture_loader import ALLOWED_TOOLS, DENIED_TOOLS, TARGET_NAME, tool_action_name
except ImportError:  # pragma: no cover - Lambda flat zip
    from fixture_loader import ALLOWED_TOOLS, DENIED_TOOLS, TARGET_NAME, tool_action_name

AUTO_DISBURSE_LIMIT_USD = 5000


@dataclass(frozen=True)
class PolicyDecision:
    effect: str  # ALLOW | DENY
    reason: str
    matched_rule: str
    tool_name: str
    action: str
    enforcement_mode: str = "ENFORCE"
    backend_invoked: bool = False


FORBID_DISBURSE_CEDAR = (
    f'forbid(principal, action == AgentCore::Action::"{TARGET_NAME}___approve_and_disburse_loan", '
    'resource == AgentCore::Gateway::"<gateway-arn>") '
    f"when {{ context.input.requested_amount_usd > {AUTO_DISBURSE_LIMIT_USD} }};"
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


def permit_auto_disburse_cedar(gateway_arn: str = "<gateway-arn>") -> str:
    return (
        f'permit(principal, action == AgentCore::Action::"{TARGET_NAME}___approve_and_disburse_loan", '
        f'resource == AgentCore::Gateway::"{gateway_arn}") '
        f"when {{ context.input.requested_amount_usd <= {AUTO_DISBURSE_LIMIT_USD} }};"
    )


def forbid_disburse_cedar(gateway_arn: str = "<gateway-arn>") -> str:
    return (
        f'forbid(principal, action == AgentCore::Action::"{TARGET_NAME}___approve_and_disburse_loan", '
        f'resource == AgentCore::Gateway::"{gateway_arn}") '
        f"when {{ context.input.requested_amount_usd > {AUTO_DISBURSE_LIMIT_USD} }};"
    )


def evaluate_tool_call(
    tool_name: str,
    arguments: dict[str, Any] | None = None,
    *,
    gateway_arn: str = "arn:aws:bedrock-agentcore:us-west-2:000000000000:gateway/lab-example",
) -> PolicyDecision:
    """Evaluate a tool call the way the lab Gateway Policy would.

    Default-deny: only explicitly permitted tools are ALLOW.
    approve_and_disburse_loan is permitted up to $5,000 USD and forbidden above $5,000 USD.
    """
    arguments = arguments or {}
    action = tool_action_name(tool_name)

    if tool_name in DENIED_TOOLS:
        raw_amount = arguments.get("requested_amount_usd")
        try:
            amount = float(raw_amount) if raw_amount is not None else None
        except (TypeError, ValueError):
            amount = None

        if amount is not None and 0 < amount <= AUTO_DISBURSE_LIMIT_USD:
            return PolicyDecision(
                effect="ALLOW",
                reason=(
                    f"Cedar permit matched auto-disbursement threshold "
                    f"(<= ${AUTO_DISBURSE_LIMIT_USD} USD)."
                ),
                matched_rule=permit_auto_disburse_cedar(gateway_arn),
                tool_name=tool_name,
                action=action,
                backend_invoked=True,
            )

        return PolicyDecision(
            effect="DENY",
            reason=(
                f"Cedar forbid matched requested_amount_usd > ${AUTO_DISBURSE_LIMIT_USD} USD; "
                "Gateway Policy ENFORCE stops the call before Lambda."
            ),
            matched_rule=forbid_disburse_cedar(gateway_arn),
            tool_name=tool_name,
            action=action,
            backend_invoked=False,
        )

    if tool_name in ALLOWED_TOOLS:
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
