"""Synthetic Harborline Credit Union fixtures (100% fictional)."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

_HERE = Path(__file__).resolve().parent
# Package layout: labs/.../backend/fixtures.py -> ../fixtures
# Lambda zip layout: /var/task/fixtures.py + /var/task/fixtures/
FIXTURES_DIR = _HERE / "fixtures" if (_HERE / "fixtures").is_dir() else _HERE.parent / "fixtures"

ALLOWED_TOOLS = frozenset(
    {
        "check_membership_eligibility",
        "create_draft_registration",
        "prequalify_loan",
        "lookup_product_rates",
        "draft_card_dispute",
    }
)

DENIED_TOOLS = frozenset({"approve_and_disburse_loan"})

ALL_TOOLS = ALLOWED_TOOLS | DENIED_TOOLS

TARGET_NAME = "MemberOpsTools"


def load_json(name: str) -> dict[str, Any]:
    path = FIXTURES_DIR / name
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def fresh_store() -> dict[str, Any]:
    """Return an in-memory mutable store seeded from fixtures."""
    members = load_json("members.json")
    loans = load_json("loans.json")
    products = load_json("products.json")
    return {
        "applicants": {a["applicant_id"]: a for a in members["applicants"]},
        "members": {m["member_id"]: m for m in members["members"]},
        "loan_applications": {a["application_id"]: a for a in loans["applications"]},
        "auto_approval_threshold_usd": loans["auto_approval_threshold_usd"],
        "max_dti_ratio": loans["max_dti_ratio"],
        "ledger": copy.deepcopy(loans["ledger"]),
        "products": {p["product_code"]: p for p in products["products"]},
        "dispute_reason_codes": list(products["dispute_reason_codes"]),
        "draft_registrations": {},
        "draft_disputes": {},
        "invocation_log": [],
    }


def tool_action_name(tool_name: str) -> str:
    """AgentCore Gateway Cedar action name: TargetName___tool_name."""
    return f"{TARGET_NAME}___{tool_name}"
