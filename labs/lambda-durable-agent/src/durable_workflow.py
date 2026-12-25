"""Checkpoint-and-replay Durable Function workflow engine (offline simulator)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

FIXTURE_PATH = Path(__file__).resolve().parent.parent / "fixtures" / "adverse_events.json"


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


def run_regulatory_workflow(
    ctx: DurableContext,
    case: dict[str, Any],
    *,
    approval_signal: str | None = None,
) -> dict[str, Any]:
    # Step 1: Expensive LLM drafting step (must execute AT MOST ONCE across replays!)
    draft = ctx.step(
        "draft_narrative_llm",
        lambda: {
            "case_id": case["case_id"],
            "narrative": f"Synthetic MedWatch draft for {case['compound']} ({case['severity']}).",
        },
    )

    # Step 2: Pause for human-in-the-loop signoff with zero idle compute charges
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

    # Step 3: Commit approved filing
    filing = ctx.step(
        "submit_regulatory_filing",
        lambda: {"receipt_id": f"FDA-SYN-{case['case_id']}", "case_id": case["case_id"]},
    )
    return {"status": "FILED_WITH_REGULATOR", "filing": filing, "filed": True}


def run_fixture_suite() -> list[dict[str, Any]]:
    data = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    checks = []

    # Case 1: Initial run suspends -> replay with APPROVED -> crash & replay again -> LLM step ran ONLY ONCE!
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

    # Case 2 (Negative control): Human rejects critical adverse event -> filing step NEVER runs!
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
    return run_regulatory_workflow(ctx, event.get("case") or {}, approval_signal=event.get("approval_signal"))
