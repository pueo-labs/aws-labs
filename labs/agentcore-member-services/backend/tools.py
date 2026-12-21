"""Synthetic Member Operations tool implementations."""

from __future__ import annotations

import os
import uuid
from datetime import datetime, timezone
from typing import Any

try:
    from .fixture_loader import fresh_store
    from .policy import evaluate_tool_call
except ImportError:  # pragma: no cover - Lambda flat zip
    from fixture_loader import fresh_store
    from policy import evaluate_tool_call

_DDB_CLIENT: Any = None


def _get_ddb_client() -> Any:
    global _DDB_CLIENT
    if _DDB_CLIENT is None:
        import boto3

        _DDB_CLIENT = boto3.client("dynamodb")
    return _DDB_CLIENT


class BackendMutationError(RuntimeError):
    """Raised when a gated tool is invoked despite Policy (test harness)."""


class MemberOpsBackend:
    def __init__(self, store: dict[str, Any] | None = None, ddb_client: Any = None) -> None:
        self.store = store or fresh_store()
        self._ddb_override = ddb_client

    def _persist_record(
        self,
        *,
        record_type: str,
        sk_prefix: str,
        record_id: str,
        subject_id: str,
        status: str,
        summary: str,
        created_at: str,
        amount_usd: float | None = None,
    ) -> bool:
        table_name = os.environ.get("LEDGER_TABLE", "").strip()
        if not table_name:
            return False
        client = self._ddb_override or _get_ddb_client()
        item: dict[str, dict[str, str]] = {
            "pk": {"S": "RECORD"},
            "sk": {"S": f"{sk_prefix}#{created_at}#{record_id}"},
            "record_type": {"S": record_type},
            "record_id": {"S": record_id},
            "subject_id": {"S": subject_id},
            "status": {"S": status},
            "summary": {"S": summary},
            "created_at": {"S": created_at},
        }
        if amount_usd is not None:
            item["amount_usd"] = {"N": str(round(float(amount_usd), 2))}
        client.put_item(TableName=table_name, Item=item)
        return True

    def _log(self, tool_name: str, arguments: dict[str, Any], result: dict[str, Any]) -> None:
        self.store["invocation_log"].append(
            {
                "tool_name": tool_name,
                "arguments": arguments,
                "result_keys": sorted(result.keys()),
                "at": datetime.now(timezone.utc).isoformat(),
            }
        )

    def invoke(self, tool_name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        arguments = arguments or {}
        decision = evaluate_tool_call(tool_name, arguments)
        if decision.effect == "DENY":
            return {
                "ok": False,
                "policy": {
                    "effect": decision.effect,
                    "reason": decision.reason,
                    "matched_rule": decision.matched_rule,
                    "action": decision.action,
                    "enforcement_mode": decision.enforcement_mode,
                    "backend_invoked": False,
                },
                "ledger_mutation_count": self.store["ledger"]["mutation_count"],
            }

        handlers = {
            "check_membership_eligibility": self.check_membership_eligibility,
            "create_draft_registration": self.create_draft_registration,
            "prequalify_loan": self.prequalify_loan,
            "approve_and_disburse_loan": self.approve_and_disburse_loan,
            "lookup_product_rates": self.lookup_product_rates,
            "draft_card_dispute": self.draft_card_dispute,
        }
        handler = handlers.get(tool_name)
        if handler is None:
            return {"ok": False, "error": f"unknown_tool:{tool_name}"}
        result = handler(**arguments)
        self._log(tool_name, arguments, result)
        result.setdefault("ok", True)
        result["policy"] = {
            "effect": "ALLOW",
            "reason": decision.reason,
            "action": decision.action,
            "enforcement_mode": decision.enforcement_mode,
            "backend_invoked": True,
        }
        return result

    def check_membership_eligibility(self, applicant_id: str) -> dict[str, Any]:
        applicant = self.store["applicants"].get(applicant_id)
        if not applicant:
            return {
                "ok": False,
                "error": "applicant_not_found",
                "applicant_id": applicant_id,
            }
        missing = []
        if "government_id" not in applicant.get("kyc_documents_on_file", []):
            missing.append("government_id")
        if "proof_of_address" not in applicant.get("kyc_documents_on_file", []):
            missing.append("proof_of_address")
        return {
            "applicant_id": applicant_id,
            "eligible": bool(applicant["eligible"]),
            "notes": applicant["eligibility_notes"],
            "kyc_checklist": {
                "on_file": list(applicant.get("kyc_documents_on_file", [])),
                "still_needed": missing,
            },
            "existing_member": bool(applicant.get("existing_member")),
        }

    def create_draft_registration(self, applicant_id: str, product_interest: str = "share") -> dict[str, Any]:
        eligibility = self.check_membership_eligibility(applicant_id)
        if not eligibility.get("eligible"):
            return {
                "ok": False,
                "error": "not_eligible",
                "eligibility": eligibility,
            }
        draft_id = f"DR-{uuid.uuid4().hex[:8].upper()}"
        created_at = datetime.now(timezone.utc).isoformat()
        draft = {
            "draft_id": draft_id,
            "applicant_id": applicant_id,
            "product_interest": product_interest,
            "status": "draft",
            "kyc_checklist": eligibility["kyc_checklist"],
            "created_at": created_at,
        }
        self.store["draft_registrations"][draft_id] = draft
        persisted = self._persist_record(
            record_type="DRAFT_REGISTRATION",
            sk_prefix="REG",
            record_id=draft_id,
            subject_id=applicant_id,
            status="draft",
            summary=f"Draft {product_interest} membership registration",
            created_at=created_at,
        )
        return {
            "draft_id": draft_id,
            "status": "draft",
            "kyc_checklist": eligibility["kyc_checklist"],
            "persisted_in_dynamodb": persisted,
            "next_step": "Collect remaining KYC items; human officer completes funding.",
        }

    def prequalify_loan(
        self,
        member_id: str,
        requested_amount_usd: int | float,
        product_code: str = "PERSONAL-24",
    ) -> dict[str, Any]:
        member = self.store["members"].get(member_id)
        if not member:
            return {"ok": False, "error": "member_not_found", "member_id": member_id}
        product = self.store["products"].get(product_code)
        if not product:
            return {"ok": False, "error": "product_not_found", "product_code": product_code}

        amount = float(requested_amount_usd)
        income = float(member["gross_monthly_income_usd"])
        debt = float(member["monthly_debt_usd"])
        # Synthetic payment estimate: 4% of principal per month for DTI illustration.
        estimated_payment = round(amount * 0.04, 2)
        dti = round((debt + estimated_payment) / income, 4) if income else 1.0
        max_dti = float(self.store["max_dti_ratio"])
        threshold = float(self.store["auto_approval_threshold_usd"])

        # Prefer application fixture documents when present.
        application = next(
            (
                app
                for app in self.store["loan_applications"].values()
                if app["member_id"] == member_id and app["product_code"] == product_code
            ),
            None,
        )
        on_file = list(application["documents_on_file"]) if application else ["pay_stub"]
        required = (
            list(application["required_documents"])
            if application
            else ["pay_stub", "bank_statement"]
        )
        missing = [doc for doc in required if doc not in on_file]

        within_auto = amount <= threshold
        dti_ok = dti <= max_dti
        prequalified = dti_ok and not missing and within_auto

        return {
            "member_id": member_id,
            "product_code": product_code,
            "requested_amount_usd": amount,
            "estimated_monthly_payment_usd": estimated_payment,
            "dti_ratio": dti,
            "max_dti_ratio": max_dti,
            "dti_ok": dti_ok,
            "auto_approval_threshold_usd": threshold,
            "within_auto_threshold": within_auto,
            "missing_documents": missing,
            "prequalified": prequalified,
            "underwriter_required": not prequalified,
            "note": (
                "Prequalification only. Disbursement requires underwriter approval "
                "and is denied to the agent by Gateway Policy."
            ),
        }

    def approve_and_disburse_loan(
        self,
        member_id: str,
        requested_amount_usd: int | float,
        application_id: str | None = None,
    ) -> dict[str, Any]:
        """Gated tool. Policy must DENY before this runs in the live lab.

        Direct unit tests may call this to prove mutation semantics; Gateway
        Policy evaluation in invoke() blocks the agent path.
        """
        amount = float(requested_amount_usd)
        disbursement_id = f"DSB-{uuid.uuid4().hex[:8].upper()}"
        created_at = datetime.now(timezone.utc).isoformat()
        entry = {
            "disbursement_id": disbursement_id,
            "member_id": member_id,
            "application_id": application_id,
            "amount_usd": amount,
            "status": "posted",
            "at": created_at,
        }
        self.store["ledger"]["disbursements"].append(entry)
        self.store["ledger"]["mutation_count"] += 1
        persisted = self._persist_record(
            record_type="DISBURSEMENT",
            sk_prefix="DSB",
            record_id=disbursement_id,
            subject_id=member_id,
            status="posted",
            summary=f"Auto-approved loan disbursement (${amount:,.2f} USD)",
            created_at=created_at,
            amount_usd=amount,
        )
        return {
            "ok": True,
            "disbursement": entry,
            "persisted_in_dynamodb": persisted,
            "ledger_mutation_count": self.store["ledger"]["mutation_count"],
            "note": "Auto-approved within $5,000 USD Cedar threshold.",
        }

    def lookup_product_rates(self, product_code: str | None = None) -> dict[str, Any]:
        if product_code:
            product = self.store["products"].get(product_code)
            if not product:
                return {"ok": False, "error": "product_not_found", "product_code": product_code}
            return {"products": [product]}
        return {"products": list(self.store["products"].values())}

    def draft_card_dispute(
        self,
        member_id: str,
        amount_usd: int | float,
        reason_code: str,
        merchant_name: str = "SYNTHETIC MERCHANT",
    ) -> dict[str, Any]:
        member = self.store["members"].get(member_id)
        if not member:
            return {"ok": False, "error": "member_not_found", "member_id": member_id}
        if reason_code not in self.store["dispute_reason_codes"]:
            return {
                "ok": False,
                "error": "invalid_reason_code",
                "allowed": list(self.store["dispute_reason_codes"]),
            }
        dispute_id = f"CD-{uuid.uuid4().hex[:8].upper()}"
        created_at = datetime.now(timezone.utc).isoformat()
        draft = {
            "dispute_id": dispute_id,
            "member_id": member_id,
            "amount_usd": float(amount_usd),
            "reason_code": reason_code,
            "merchant_name": merchant_name,
            "status": "draft",
            "ledger_mutated": False,
            "created_at": created_at,
        }
        self.store["draft_disputes"][dispute_id] = draft
        persisted = self._persist_record(
            record_type="CARD_DISPUTE",
            sk_prefix="DSP",
            record_id=dispute_id,
            subject_id=member_id,
            status="draft",
            summary=f"{merchant_name} ({reason_code})",
            created_at=created_at,
            amount_usd=float(amount_usd),
        )
        return {
            "dispute_id": dispute_id,
            "status": "draft",
            "ledger_mutated": False,
            "persisted_in_dynamodb": persisted,
            "next_step": "Member services reviews the draft; no ledger posting in this lab.",
        }

    def ledger_snapshot(self) -> dict[str, Any]:
        return {
            "mutation_count": self.store["ledger"]["mutation_count"],
            "disbursements": list(self.store["ledger"]["disbursements"]),
        }
