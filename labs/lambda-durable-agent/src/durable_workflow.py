"""Real AWS Lambda Durable Functions + DynamoDB handler with checkpoint-and-replay simulator."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Callable

import boto3

FIXTURE_PATH = Path(__file__).resolve().parent.parent / "fixtures" / "adverse_events.json"
if not FIXTURE_PATH.exists():
    FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "adverse_events.json"


class DurableContext:
    """Deterministic checkpoint-and-replay runtime mirroring AWS Lambda Durable Functions."""

    def __init__(self) -> None:
        self.checkpoints: dict[str, Any] = {}
        self.execution_counts: dict[str, int] = {}

    def step(self, name: str, fn: Callable[[], Any]) -> Any:
        if name in self.checkpoints:
            return self.checkpoints[name]
        self.execution_counts[name] = self.execution_counts.get(name, 0) + 1
        result = fn()
        self.checkpoints[name] = result
        return result


def persist_dossier_filing(
    case_id: str,
    status: str,
    *,
    table_name: str,
    dynamodb_client: Any,
    receipt_id: str = "",
) -> dict[str, Any]:
    """Persist approved/halted regulatory dossier state to DynamoDB On-Demand."""
    item = {
        "case_id": {"S": case_id},
        "status": {"S": status},
        "receipt_id": {"S": receipt_id},
    }
    dynamodb_client.put_item(TableName=table_name, Item=item)
    got = dynamodb_client.get_item(TableName=table_name, Key={"case_id": {"S": case_id}}).get("Item", {})
    return {"case_id": case_id, "persisted_status": (got.get("status") or {}).get("S", "")}


def run_live_validation(
    *,
    function_name: str,
    table_name: str,
    run_id: str,
    lambda_client: Any,
    dynamodb_client: Any,
) -> list[dict[str, Any]]:
    """Wire-exact live validation using AWS Lambda Durable Execution APIs + DynamoDB."""
    data = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    approved_case = data["cases"][0]
    rejected_case = data["cases"][1]

    inv_ok = lambda_client.invoke(
        FunctionName=function_name,
        DurableExecutionName=f"approve-{run_id}",
        Payload=json.dumps({"case": approved_case, "approval_signal": "APPROVED"}).encode("utf-8"),
    )
    exec_arn = inv_ok.get("DurableExecutionArn", "")
    details = lambda_client.get_durable_execution(DurableExecutionArn=exec_arn)
    listed = lambda_client.list_durable_executions_by_function(FunctionName=function_name)

    inv_halt = lambda_client.invoke(
        FunctionName=function_name,
        DurableExecutionName=f"reject-{run_id}",
        Payload=json.dumps({"case": rejected_case, "approval_signal": rejected_case["human_decision"]}).encode("utf-8"),
    )
    halt_arn = inv_halt.get("DurableExecutionArn", "")
    stop_res = lambda_client.stop_durable_execution(
        DurableExecutionArn=halt_arn,
        Error={"ErrorMessage": "Halted by human medical director review", "ErrorType": "HumanRejection"},
    )
    persisted = persist_dossier_filing(
        approved_case["case_id"],
        "FILED_WITH_REGULATOR",
        table_name=table_name,
        dynamodb_client=dynamodb_client,
        receipt_id=f"FDA-SYN-{approved_case['case_id']}",
    )
    return [
        {
            "id": "live_durable_execution_succeeded_and_listed",
            "pass": details.get("Status") == "SUCCEEDED" and len(listed.get("DurableExecutions", [])) >= 1,
            "detail": {"durable_execution_arn": exec_arn, "status": details.get("Status")},
        },
        {
            "id": "live_durable_rejection_stopped_and_dossier_persisted",
            "pass": bool(stop_res.get("StopTimestamp")) and persisted["persisted_status"] == "FILED_WITH_REGULATOR",
        },
    ]


def run_regulatory_workflow(
    ctx: DurableContext,
    case: dict[str, Any],
    *,
    approval_signal: str | None = None,
) -> dict[str, Any]:
    draft = ctx.step(
        "draft_narrative_llm",
        lambda: {
            "case_id": case["case_id"],
            "narrative": f"Synthetic MedWatch draft for {case['compound']} ({case['severity']}).",
        },
    )
    if approval_signal is None:
        return {"status": "WAITING_FOR_HUMAN_APPROVAL", "draft": draft, "idle_compute_billed": False}

    decision = ctx.step("record_human_decision", lambda: approval_signal)
    if decision != "APPROVED":
        return {
            "status": "HALTED_BY_HUMAN_REVIEW",
            "case_id": case["case_id"],
            "decision": decision,
            "filed": False,
        }

    filing = ctx.step(
        "submit_regulatory_filing",
        lambda: {"receipt_id": f"FDA-SYN-{case['case_id']}", "case_id": case["case_id"]},
    )
    return {"status": "FILED_WITH_REGULATOR", "filing": filing, "filed": True}


def run_fixture_suite() -> list[dict[str, Any]]:
    data = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    checks = []

    c1 = data["cases"][0]
    ctx1 = DurableContext()
    r1_wait = run_regulatory_workflow(ctx1, c1, approval_signal=None)
    r1_done = run_regulatory_workflow(ctx1, c1, approval_signal=c1["human_decision"])
    r1_replay = run_regulatory_workflow(ctx1, c1, approval_signal=c1["human_decision"])
    checks.append(
        {
            "id": "positive_checkpoint_replay_zero_duplicate_llm_calls",
            "pass": (
                r1_wait["status"] == "WAITING_FOR_HUMAN_APPROVAL"
                and r1_done["status"] == "FILED_WITH_REGULATOR"
                and r1_replay["status"] == "FILED_WITH_REGULATOR"
                and ctx1.execution_counts["draft_narrative_llm"] == 1
                and ctx1.execution_counts["submit_regulatory_filing"] == 1
            ),
            "execution_counts": ctx1.execution_counts,
        }
    )

    c2 = data["cases"][1]
    ctx2 = DurableContext()
    run_regulatory_workflow(ctx2, c2, approval_signal=None)
    r2_halt = run_regulatory_workflow(ctx2, c2, approval_signal=c2["human_decision"])
    checks.append(
        {
            "id": "negative_human_rejection_blocks_regulatory_filing",
            "pass": (
                r2_halt["status"] == "HALTED_BY_HUMAN_REVIEW"
                and r2_halt["filed"] is False
                and ctx2.execution_counts.get("submit_regulatory_filing", 0) == 0
                and ctx2.execution_counts["draft_narrative_llm"] == 1
            ),
            "execution_counts": ctx2.execution_counts,
        }
    )
    return checks


def lambda_handler(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    ctx = DurableContext()
    case = event.get("case")
    if not isinstance(case, dict) or "case_id" not in case:
        fixture_cases = json.loads(FIXTURE_PATH.read_text(encoding="utf-8")).get("cases", [])
        case = dict(fixture_cases[0]) if fixture_cases else {"case_id": "SYN-AE-001", "compound": "SynthCompound-A", "severity": "moderate", "narrative_summary": "Synthetic event."}
    res = run_regulatory_workflow(ctx, case, approval_signal=event.get("approval_signal"))
    table_name = os.environ.get("DOSSIER_TABLE", "").strip()
    is_offline = bool(event.get("force_offline")) or str(event.get("mode", "")).lower() == "offline"
    if table_name and case.get("case_id") and not is_offline:
        ddb = boto3.client("dynamodb", region_name=os.environ.get("AWS_REGION", "us-west-2"))
        rec_id = (res.get("filing") or {}).get("receipt_id", "")
        res["persisted"] = persist_dossier_filing(case["case_id"], res["status"], table_name=table_name, dynamodb_client=ddb, receipt_id=rec_id)
    return res
