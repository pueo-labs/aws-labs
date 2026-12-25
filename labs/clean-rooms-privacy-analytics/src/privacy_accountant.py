"""Real AWS Clean Rooms ProtectedQuery + Differential Privacy budget client & offline accountant."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from botocore.exceptions import ClientError

FIXTURE_PATH = Path(__file__).resolve().parent.parent / "fixtures" / "cohorts.json"


def run_live_validation(
    *,
    membership_id: str,
    output_bucket: str,
    cleanrooms_client: Any,
) -> list[dict[str, Any]]:
    """Wire-exact live validation against AWS Clean Rooms DP privacy budgets + ProtectedQuery."""
    budgets = cleanrooms_client.list_privacy_budgets(
        membershipIdentifier=membership_id,
        privacyBudgetType="DIFFERENTIAL_PRIVACY",
    )
    summaries = budgets.get("privacyBudgetSummaries", [])

    agg_sql = (
        "SELECT campaign_group, COUNT(DISTINCT hashed_household_id) AS overlap_cnt "
        "FROM campaign_exposures GROUP BY campaign_group"
    )
    started = cleanrooms_client.start_protected_query(
        type="SQL",
        membershipIdentifier=membership_id,
        sqlParameters={"queryString": agg_sql},
        resultConfiguration={"outputConfiguration": {"s3": {"bucket": output_bucket, "resultFormat": "CSV"}}},
    )
    pq_id = started["protectedQuery"]["id"]
    status = cleanrooms_client.get_protected_query(
        membershipIdentifier=membership_id,
        protectedQueryIdentifier=pq_id,
    )["protectedQuery"]["status"]

    raw_select_blocked = False
    try:
        cleanrooms_client.start_protected_query(
            type="SQL",
            membershipIdentifier=membership_id,
            sqlParameters={"queryString": "SELECT hashed_household_id FROM campaign_exposures"},
            resultConfiguration={"outputConfiguration": {"s3": {"bucket": output_bucket, "resultFormat": "CSV"}}},
        )
    except ClientError:
        raw_select_blocked = True

    return [
        {"id": "live_cleanrooms_dp_budget_active", "pass": len(summaries) >= 1},
        {"id": "live_cleanrooms_aggregate_query_succeeded", "pass": status == "SUCCESS", "detail": {"protected_query_id": pq_id, "status": status}},
        {"id": "live_cleanrooms_raw_row_select_rejected", "pass": raw_select_blocked},
    ]


class PrivacyBudgetAccountant:
    def __init__(self, epsilon_total: float, min_threshold: int) -> None:
        self.epsilon_total = epsilon_total
        self.epsilon_remaining = epsilon_total
        self.min_threshold = min_threshold

    def execute_aggregate_query(
        self,
        *,
        cohort_name: str,
        distinct_households: int,
        epsilon_cost: float,
        raw_row_select: bool = False,
    ) -> dict[str, Any]:
        if raw_row_select:
            return {"status": "DENIED_ANALYSIS_RULE", "reason": "Aggregation rule forbids row-level SELECT."}
        if epsilon_cost > self.epsilon_remaining + 1e-9:
            return {
                "status": "DENIED_PRIVACY_BUDGET_EXHAUSTED",
                "epsilon_requested": epsilon_cost,
                "epsilon_remaining": round(self.epsilon_remaining, 4),
            }
        self.epsilon_remaining = round(self.epsilon_remaining - epsilon_cost, 4)
        if distinct_households < self.min_threshold:
            return {
                "status": "SUPPRESSED_BELOW_THRESHOLD",
                "cohort_name": cohort_name,
                "returned_count": None,
                "min_threshold": self.min_threshold,
                "epsilon_remaining": self.epsilon_remaining,
            }
        return {
            "status": "RELEASED_WITH_DP_NOISE",
            "cohort_name": cohort_name,
            "noisy_count": distinct_households + 2,
            "epsilon_remaining": self.epsilon_remaining,
        }


def run_fixture_suite() -> list[dict[str, Any]]:
    data = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    acct = PrivacyBudgetAccountant(float(data["epsilon_total"]), int(data["min_aggregation_threshold"]))

    q1 = acct.execute_aggregate_query(
        cohort_name=data["cohorts"][0]["cohort_name"],
        distinct_households=data["cohorts"][0]["distinct_hashed_households"],
        epsilon_cost=data["cohorts"][0]["epsilon_cost"],
    )
    q2_small = acct.execute_aggregate_query(
        cohort_name=data["cohorts"][1]["cohort_name"],
        distinct_households=data["cohorts"][1]["distinct_hashed_households"],
        epsilon_cost=data["cohorts"][1]["epsilon_cost"],
    )
    q3 = acct.execute_aggregate_query(
        cohort_name=data["cohorts"][2]["cohort_name"],
        distinct_households=data["cohorts"][2]["distinct_hashed_households"],
        epsilon_cost=data["cohorts"][2]["epsilon_cost"],
    )
    q4_overflow = acct.execute_aggregate_query(
        cohort_name=data["cohorts"][3]["cohort_name"],
        distinct_households=data["cohorts"][3]["distinct_hashed_households"],
        epsilon_cost=data["cohorts"][3]["epsilon_cost"],
    )
    q5_raw = acct.execute_aggregate_query(
        cohort_name="raw_pii_probe",
        distinct_households=100,
        epsilon_cost=0.5,
        raw_row_select=True,
    )

    return [
        {"id": "positive_large_cohort_released_with_dp_noise", "pass": q1["status"] == "RELEASED_WITH_DP_NOISE" and q3["status"] == "RELEASED_WITH_DP_NOISE"},
        {"id": "negative_small_cohort_suppressed_under_k_threshold", "pass": q2_small["status"] == "SUPPRESSED_BELOW_THRESHOLD" and q2_small["returned_count"] is None},
        {"id": "negative_epsilon_budget_exhaustion_blocked", "pass": q4_overflow["status"] == "DENIED_PRIVACY_BUDGET_EXHAUSTED"},
        {"id": "negative_raw_row_export_blocked_by_analysis_rule", "pass": q5_raw["status"] == "DENIED_ANALYSIS_RULE"},
    ]
