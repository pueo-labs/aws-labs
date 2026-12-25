#!/usr/bin/env python3
from __future__ import annotations

import sys
from pathlib import Path

LAB_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(LAB_ROOT.parent.parent))
from shared.aws_labs_core.lab_cli import run_plan_cli

if __name__ == "__main__":
    raise SystemExit(
        run_plan_cli(
            LAB_ROOT,
            stack_prefix="breval",
            price_card={
                "label": "estimate_unmeasured",
                "date": "2026-12-24",
                "currency": "USD",
                "target_under": 0.14,
                "measured": False,
                "single_run": {
                    "agentcore_browser_session": {"estimate_usd": 0.008, "unit": "$0.0895/vCPU-hr + $0.00945/GB-hr active session"},
                    "agentcore_online_evaluation": {"estimate_usd": 0.004, "unit": "$0.50 per 1,000 sampled evaluations"},
                    "agentcore_code_based_evaluator_lambda": {"estimate_usd": 0.002, "unit": "CodeBased evaluator + Lambda rubric"},
                    "s3_storage": {"estimate_usd": 0.001, "unit": "1-day encrypted recording lifecycle"},
                    "lambda_and_logs": {"estimate_usd": 0.001},
                    "total_estimate_usd": 0.016,
                },
                "idle_day": {"estimate_usd": 0.0, "notes": "Browser sessions stop immediately in finally; OnlineEvaluationConfig incurs $0 when zero traces arrive."},
                "persistent_charges_if_not_destroyed": {"estimate_usd_per_day": 0.001},
            },
            permissions_summary=[
                "BrowserRole scoped strictly to s3:PutObject on RecordingBucket/recordings/*",
                "OnlineEvalRole scoped to TraceSourceLogGroup read, EvalOutputLogGroup write, and ComplianceEvaluator Evaluate",
            ],
            short_lived_resources=[
                "AWS::BedrockAgentCore::BrowserCustom (BrowserSigning=true, RecordingConfig -> TLS S3 bucket)",
                "AWS::BedrockAgentCore::Evaluator (CodeBased Lambda rubric) + AWS::BedrockAgentCore::OnlineEvaluationConfig",
                "AWS::S3::Bucket (1-day expiry) + AWS::Lambda::Function + 3 AWS::Logs::LogGroup (7-day retention)",
            ],
            could_incur_charges=[
                "AgentCore Browser active session vCPU/memory",
                "AgentCore Online Evaluation & CodeBased Evaluator runs",
                "S3 recording storage & CloudWatch Logs",
            ],
        )
    )
