#!/usr/bin/env python3
"""Live Sandbox Budget Planner for all 23 aws-labs ($0.00 AWS spend to compute).

Models realistic public on-demand AWS budgets (no free tier assumed, conservative
agent token-amplification headroom included) across three operator scenarios:
1. Quick Smoke Test (~10 min): deploy -> automated validate.py -> immediate destroy.py
2. 1-Hour Live Demo (1 hr deployed, ~30-50 active demo interactions): stakeholder demo -> destroy.py
3. 1-Day Workshop / Team Review (24 hrs deployed, ~120-200 active interactions): full-day hands-on -> destroy.py
"""

from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
LABS_DIR = REPO_ROOT / "labs"
PRICING_PATH = REPO_ROOT / "pricing" / "us-west-2.json"

SCENARIO_PROFILES: dict[str, dict[str, Any]] = {
    "smoke_10m": {
        "label": "Quick Smoke (~10 min)",
        "hours_deployed": 0.17,
        "demo_interactions": 1,
        "description": "Deploy, run automated validate.py positive/negative controls once, destroy immediately.",
    },
    "live_demo_1h": {
        "label": "1-Hour Live Demo",
        "hours_deployed": 1.0,
        "demo_interactions": 40,
        "description": "1 hour deployed with ~40 live interactive calls/queries (or ~10 heavy Clean Rooms/BDA jobs), then destroy.",
    },
    "workshop_1d": {
        "label": "1-Day Workshop (24h)",
        "hours_deployed": 24.0,
        "demo_interactions": 160,
        "description": "24 hours deployed for team review with ~160 interactive calls/queries (or ~40 heavy Clean Rooms/BDA jobs), then destroy.",
    },
}


class _CfnLoader(yaml.SafeLoader):
    pass


for _tag in ("!Ref", "!Sub", "!GetAtt", "!Join", "!Select", "!Split", "!FindInMap", "!If", "!Not", "!Equals", "!And", "!Or", "!Condition", "!ImportValue", "!Base64"):
    _CfnLoader.add_constructor(_tag, lambda loader, node, t=_tag: {t: None})


def _load_plan_price_card(lab_dir: Path) -> dict[str, Any]:
    proc = subprocess.run(
        [sys.executable, str(lab_dir / "scripts" / "plan.py"), "--run-id", "Budget01"],
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(proc.stdout).get("price_card") or {}


def _resource_types(lab_dir: Path) -> set[str]:
    doc = yaml.load((lab_dir / "infra" / "template.yaml").read_text(encoding="utf-8"), Loader=_CfnLoader) or {}
    return {str(r.get("Type", "")) for r in (doc.get("Resources") or {}).values() if isinstance(r, dict)}


def _round_budget_cap(estimated_usd: float) -> float:
    """Recommend a conservative AWS Budgets alert threshold (1.5x buffer, >= $0.50)."""
    buffered = max(0.50, estimated_usd * 1.5)
    if buffered <= 1.0:
        return 1.0
    if buffered <= 5.0:
        return round(math.ceil(buffered * 2) / 2.0, 2)
    return float(math.ceil(buffered))


def estimate_lab_budgets(lab_dir: Path) -> dict[str, Any]:
    manifest = json.loads((lab_dir / "manifest.json").read_text(encoding="utf-8"))
    card = _load_plan_price_card(lab_dir)
    rtypes = _resource_types(lab_dir)

    single_run = float((card.get("single_run") or {}).get("total_estimate_usd", 0.01))
    persistent_day = float((card.get("persistent_charges_if_not_destroyed") or {}).get("estimate_usd_per_day", 0.0))

    # Exact hourly clock burn (e.g. Kinesis ON_DEMAND = $0.04/stream-hour -> $0.96/day)
    hourly_clock_usd = 0.0
    if "AWS::Kinesis::Stream" in rtypes:
        hourly_clock_usd += 0.04
    elif persistent_day > 0:
        hourly_clock_usd += persistent_day / 24.0

    # Per-interactive-demo-call variable burn (public on-demand, zero free tier, 3x agent token amplification headroom)
    per_call_usd = 0.0005  # baseline Lambda + CloudWatch JSON logs + S3/DDB/Glue
    heavy_unit_note = "40 calls (1h) / 160 calls (1d)"
    demo_1h_calls = 40
    demo_1d_calls = 160
    cost_drivers: list[str] = []

    if "AWS::BedrockAgentCore::Runtime" in rtypes or "AWS::BedrockAgentCore::Harness" in rtypes:
        # Active microVM (~6s active CPU @ $0.1505/vCPU-hr + 1GB RAM @ $0.0199/GB-hr) + Nova Lite 3x agent loop (~4k tok)
        per_call_usd += 0.0018
        cost_drivers.append("AgentCore microVM active CPU/RAM + Nova Lite agent loop")
    if "AWS::BedrockAgentCore::BrowserCustom" in rtypes or "AWS::BedrockAgentCore::CodeInterpreterCustom" in rtypes:
        # ~30s active sandbox session per demo run (~$0.0011)
        per_call_usd += 0.0015
        cost_drivers.append("AgentCore sandbox active session vCPU/RAM")
    if "AWS::BedrockAgentCore::OnlineEvaluationConfig" in rtypes or "AWS::BedrockAgentCore::Evaluator" in rtypes:
        per_call_usd += 0.001
        cost_drivers.append("AgentCore Evaluator / Online Evaluation")
    if "AWS::BedrockAgentCore::Gateway" in rtypes or "AWS::BedrockAgentCore::Policy" in rtypes:
        per_call_usd += 0.0001
    if "AWS::Bedrock::AutomatedReasoningPolicy" in rtypes or "AWS::Bedrock::Guardrail" in rtypes or "AWS::Bedrock::EnforcedGuardrailConfiguration" in rtypes:
        # Multi-policy guardrail + Automated Reasoning check (~2 text units/call @ $0.17-$0.75/1k)
        per_call_usd += 0.0012
        cost_drivers.append("Bedrock Guardrails / Automated Reasoning checks")
    if "AWS::Bedrock::DataAutomationProject" in rtypes:
        # $0.04 per custom document page -> model 10 pages in 1h demo, 40 pages in 1d workshop
        per_call_usd += 0.042
        demo_1h_calls = 10
        demo_1d_calls = 40
        heavy_unit_note = "10 PDF pages (1h) / 40 PDF pages (1d)"
        cost_drivers.append("Bedrock Data Automation ($0.04/custom page)")
    if "AWS::CleanRooms::Collaboration" in rtypes:
        # 32-CRPU x 60s minimum floor = $0.032 per SQL query -> model 10 queries in 1h demo, 35 in 1d workshop
        per_call_usd += 0.035
        demo_1h_calls = 10
        demo_1d_calls = 35
        heavy_unit_note = "10 SQL queries (1h) / 35 SQL queries (1d)"
        cost_drivers.append("Clean Rooms 32-CRPU 60s floor ($0.032/query)")
    if "AWS::CleanRoomsML::TrainingDataset" in rtypes:
        per_call_usd += 0.015
        cost_drivers.append("Clean Rooms ML audience scoring")
    if "AWS::Bedrock::IntelligentPromptRouter" in rtypes:
        # Blended 75% Nova Lite + 25% Nova Pro (~2k tokens/ticket)
        per_call_usd += 0.0014
        cost_drivers.append("Routed Nova Lite/Pro tokens")
    if "AWS::Bedrock::Flow" in rtypes:
        per_call_usd += 0.0006
        cost_drivers.append("Bedrock Flows node transitions + Nova Lite")
    if "AWS::S3Vectors::Index" in rtypes or "AWS::Bedrock::KnowledgeBase" in rtypes:
        per_call_usd += 0.0003
        cost_drivers.append("S3 Vectors query + Titan Embed v2")
    if "AWS::DSQL::Cluster" in rtypes:
        per_call_usd += 0.0004
        cost_drivers.append("Aurora DSQL DPUs")
    if "AWS::Kinesis::Stream" in rtypes:
        cost_drivers.append("Kinesis ON_DEMAND ($0.04/hr clock until destroyed)")
    if "AWS::Athena::WorkGroup" in rtypes:
        # 10 MB minimum Athena scan @ $5/TB = $0.000048/query (capped at 100 MB = $0.00048)
        per_call_usd += 0.0002
        cost_drivers.append("Athena pruned queries (100 MB cutoff)")
    if "AWS::EntityResolution::MatchingWorkflow" in rtypes or "AWS::EntityResolution::IdMappingWorkflow" in rtypes:
        per_call_usd += 0.001
        cost_drivers.append("Entity Resolution ($0.25/1k records)")
    if "AWS::DataZone::Domain" in rtypes:
        per_call_usd += 0.0003
        cost_drivers.append("DataZone V2 catalog API calls")

    if not cost_drivers:
        cost_drivers.append("Lambda + DynamoDB On-Demand + CloudWatch Logs")

    # Compute 3 scenarios (smoke is exact plan.py single_run; 1h & 1d add setup/single_run + active demo + clock burn)
    smoke_usd = round(single_run, 4)
    demo_1h_usd = round(max(single_run, single_run + (demo_1h_calls * per_call_usd) + (hourly_clock_usd * 1.0)), 4)
    workshop_1d_usd = round(max(demo_1h_usd, single_run + (demo_1d_calls * per_call_usd) + (hourly_clock_usd * 24.0)), 4)

    return {
        "slug": manifest["slug"],
        "title": manifest["title"],
        "industry": manifest["industry"],
        "smoke_10m_usd": smoke_usd,
        "live_demo_1h_usd": demo_1h_usd,
        "workshop_1d_usd": workshop_1d_usd,
        "hourly_idle_clock_usd": round(hourly_clock_usd, 4),
        "idle_24h_if_forgotten_usd": round(hourly_clock_usd * 24.0, 4),
        "per_demo_interaction_usd": round(per_call_usd, 5),
        "demo_volume_assumption": heavy_unit_note,
        "recommended_1h_budget_cap_usd": _round_budget_cap(demo_1h_usd),
        "recommended_1d_budget_cap_usd": _round_budget_cap(workshop_1d_usd),
        "primary_cost_drivers": cost_drivers,
        "hourly_clock_warning": hourly_clock_usd >= 0.01,
    }


def build_all_budgets() -> dict[str, Any]:
    pricing = json.loads(PRICING_PATH.read_text(encoding="utf-8"))
    labs = [estimate_lab_budgets(p.parent) for p in sorted(LABS_DIR.glob("*/manifest.json"))]

    def _sum(items: list[dict[str, Any]], key: str) -> float:
        return round(sum(float(x[key]) for x in items), 4)

    flagship_slugs = {
        "regulated-claims-copilot",
        "bedrock-kb-s3vectors",
        "agentcore-gateway-traffic-governance",
        "dsql-cdc-iceberg-stream",
        "s3-metadata-governance",
    }
    flagship = [x for x in labs if x["slug"] in flagship_slugs]
    issue1 = [x for x in labs if x["slug"] == "agentcore"]

    packs = {
        "issue_1_qualification": {
            "name": "Pack A: Issue #1 Live Qualification (agentcore)",
            "lab_count": len(issue1),
            "smoke_10m_usd": _sum(issue1, "smoke_10m_usd"),
            "live_demo_1h_usd": _sum(issue1, "live_demo_1h_usd"),
            "workshop_1d_usd": _sum(issue1, "workshop_1d_usd"),
            "recommended_budget_cap_usd": 1.0,
        },
        "flagship_5_demo_pack": {
            "name": "Pack B: Top 5 Flagship Dec-2026 Pilot Pack",
            "labs": sorted(flagship_slugs),
            "lab_count": len(flagship),
            "smoke_10m_usd": _sum(flagship, "smoke_10m_usd"),
            "live_demo_1h_usd": _sum(flagship, "live_demo_1h_usd"),
            "workshop_1d_usd": _sum(flagship, "workshop_1d_usd"),
            "recommended_budget_cap_usd": _round_budget_cap(_sum(flagship, "workshop_1d_usd")),
        },
        "all_23_labs_portfolio": {
            "name": "Pack C: Complete 23-Lab Portfolio",
            "lab_count": len(labs),
            "smoke_10m_usd": _sum(labs, "smoke_10m_usd"),
            "live_demo_1h_usd": _sum(labs, "live_demo_1h_usd"),
            "workshop_1d_usd": _sum(labs, "workshop_1d_usd"),
            "recommended_1h_budget_cap_usd": _round_budget_cap(_sum(labs, "live_demo_1h_usd")),
            "recommended_1d_budget_cap_usd": _round_budget_cap(_sum(labs, "workshop_1d_usd")),
        },
    }

    return {
        "pricing_snapshot_date": pricing.get("snapshot_date"),
        "region": pricing.get("region", "us-west-2"),
        "free_tier_assumed": False,
        "label": "estimate_unmeasured_public_list_prices",
        "scenarios": SCENARIO_PROFILES,
        "packs": packs,
        "labs": labs,
    }


def render_markdown_guide(report: dict[str, Any]) -> str:
    lines: list[str] = [
        "# Live Sandbox Budget Guide (10-Min Smoke vs 1-Hour Demo vs 1-Day Workshop)",
        "",
        f"> **Pricing Snapshot:** `{report['pricing_snapshot_date']}` (`{report['region']}`, public on-demand AWS list prices, **no AWS Free Tier assumed**, conservative 3x agent token-amplification headroom included). All numbers are unmeasured pre-deploy estimates to help you set safe AWS Budgets caps before running any live sandbox deployment.",
        "",
        "## Executive Budget Summary (Curated Packs)",
        "",
        "| Budget Pack | Labs | Quick Smoke (~10 min) | 1-Hour Live Demo | 1-Day Workshop (24h) | Suggested AWS Budget Cap |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for p in report["packs"].values():
        cap = p.get("recommended_budget_cap_usd", p.get("recommended_1d_budget_cap_usd"))
        lines.append(
            f"| **{p['name']}** | {p['lab_count']} | `${p['smoke_10m_usd']:.2f}` | `${p['live_demo_1h_usd']:.2f}` | `${p['workshop_1d_usd']:.2f}` | **`${cap:.2f}`** |"
        )

    lines.extend(
        [
            "",
            "### Key FinOps Takeaways Before You Deploy Anything Live",
            "",
            "- **22 of 23 labs have `$0.00/hr` idle compute burn** (strictly pay-per-request serverless; zero NAT Gateways, zero OpenSearch OCUs, zero provisioned RDS/Redshift/EKS nodes).",
            "- **1 lab has an active hourly clock (`dsql-cdc-iceberg-stream`):** Amazon Kinesis Data Streams `ON_DEMAND` bills `$0.04/stream-hour` (`$0.96/24h`) while active. Run `destroy.py` immediately after your demo.",
            "- **2 labs have higher per-call floors during interactive demos:**",
            "  - **Clean Rooms labs (`clean-rooms-privacy-analytics`, `clean-rooms-ml-id-mapping`):** 32-CRPU x 60s minimum query floor = `$0.032/query` (`~$0.35-$0.50` for 10 live SQL queries).",
            "  - **Bedrock Data Automation (`bedrock-data-automation`):** `$0.04/document page` custom extraction (`~$0.47` for 10 pages, `~$1.73` for 40 pages).",
            "- **Always destroy cleanly:** Every lab ships `scripts/destroy.py` (which empties S3 buckets automatically before `delete-stack`) and `verify_clean` checks so your post-demo ongoing bill returns to **`$0.00/day`**.",
            "",
            "## Per-Lab Live Sandbox Budget Matrix (All 23 Labs)",
            "",
            "| # | Lab | Quick Smoke (~10m) | 1-Hour Demo | 1-Day Workshop (24h) | 24h Idle Clock* | Suggested 1-Day Cap | Demo Volume & Primary Cost Drivers |",
            "| ---: | --- | ---: | ---: | ---: | ---: | ---: | --- |",
        ]
    )
    for idx, lab in enumerate(report["labs"], 1):
        clock_str = f"**`${lab['idle_24h_if_forgotten_usd']:.2f}`**" if lab["hourly_clock_warning"] else f"`${lab['idle_24h_if_forgotten_usd']:.3f}`"
        drivers = "; ".join(lab["primary_cost_drivers"][:2])
        lines.append(
            f"| {idx} | [`{lab['slug']}`](../labs/{lab['slug']}/README.md) | `${lab['smoke_10m_usd']:.4f}` | `${lab['live_demo_1h_usd']:.2f}` | `${lab['workshop_1d_usd']:.2f}` | {clock_str} | `${lab['recommended_1d_budget_cap_usd']:.2f}` | {lab['demo_volume_assumption']} ({drivers}) |"
        )

    lines.extend(
        [
            "",
            "*\\*24h Idle Clock shows approximate ongoing storage/stream cost if you forget to run `scripts/destroy.py` for 24 hours.*",
            "",
            "## Practical Sandbox Budget Guardrails (Recommended Before Live Runs)",
            "",
            "1. **Set a hard `$5.00/month` AWS Budgets alert** (email at 50% and 80%) on your dedicated sandbox AWS account.",
            "2. **Start with Pack A (`agentcore`, ~$0.02 smoke / ~$0.10 1-hour demo)** or **Pack B (Top 5 Flagship Pack, ~$0.11 smoke / ~$0.38 1-hour demo / ~$2.10 full 24h workshop)**.",
            "3. **Run `plan.py` first and `destroy.py --redact` last:**",
            "   ```bash",
            "   python labs/<slug>/scripts/plan.py --run-id Demo01",
            "   python labs/<slug>/scripts/deploy.py --run-id Demo01 --sandbox-confirm yes-sandbox --allowed-account-id <12-digit-id>",
            "   python labs/<slug>/scripts/validate.py --run-id Demo01",
            "   python labs/<slug>/scripts/destroy.py --run-id Demo01 --region us-west-2 --redact",
            "   ```",
            "4. **Verify via `tools/budget_planner.py`:** Regenerate this guide anytime with `python tools/budget_planner.py --markdown docs/SANDBOX_BUDGET_GUIDE.md`.",
            "",
        ]
    )
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Compute 10m/1h/1d live sandbox budgets for all 23 labs ($0 AWS spend)")
    parser.add_argument("--lab", default=None, help="Optional single lab slug")
    parser.add_argument("--markdown", default=None, help="Optional path to write SANDBOX_BUDGET_GUIDE.md")
    args = parser.parse_args()

    if args.lab:
        lab_dir = LABS_DIR / args.lab
        if not (lab_dir / "manifest.json").exists():
            print(json.dumps({"error": f"Unknown lab '{args.lab}'"}))
            return 1
        print(json.dumps(estimate_lab_budgets(lab_dir), indent=2))
        return 0

    report = build_all_budgets()
    if args.markdown:
        out_path = Path(args.markdown)
        out_path.write_text(render_markdown_guide(report), encoding="utf-8")
        print(json.dumps({"generated": str(out_path), "lab_count": len(report["labs"]), "packs": report["packs"]}, indent=2))
        return 0

    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
