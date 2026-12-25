"""Shared helpers for plan / deploy / validate / destroy (no secrets persisted)."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

LAB_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = LAB_ROOT.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from shared.aws_labs_core.lifecycle import (  # noqa: E402
    excluded_from_frugal_defaults,
)

MANIFEST_PATH = LAB_ROOT / "manifest.json"
TEMPLATE_PATH = LAB_ROOT / "infra" / "template.yaml"
RUNS_DIR = LAB_ROOT / ".runs"

RUN_ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9]{2,23}$")
_ARN_ACCOUNT_RE = re.compile(r"(arn:aws[^:]*:[^:]*:[^:]*:)\d{12}(:)")
_JSON_ACCOUNT_RE = re.compile(r'("(?:account_id|accountId|Account)"\s*:\s*")\d{12}(")')
_COLON_ACCOUNT_RE = re.compile(r":\d{12}:")


def load_manifest() -> dict[str, Any]:
    with MANIFEST_PATH.open(encoding="utf-8") as handle:
        return json.load(handle)


def template_digest(path: Path = TEMPLATE_PATH) -> str:
    data = path.read_bytes()
    return hashlib.sha256(data).hexdigest()


def ensure_run_id(run_id: str) -> str:
    if not RUN_ID_RE.match(run_id):
        raise SystemExit(
            f"Invalid RunId '{run_id}'. Use 3-24 alphanumeric chars starting with a letter."
        )
    return run_id


def redact_account_ids(text: str) -> str:
    """Scrub 12-digit AWS account IDs in ARNs and JSON account fields."""
    redacted = _ARN_ACCOUNT_RE.sub(r"\1<account-id>\2", text)
    redacted = _JSON_ACCOUNT_RE.sub(r"\1<account-id>\2", redacted)
    redacted = _COLON_ACCOUNT_RE.sub(":<account-id>:", redacted)
    return redacted


def stack_name(run_id: str) -> str:
    return f"acms-{run_id.lower().replace('_', '-')}"


def inventory_path(run_id: str) -> Path:
    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    return RUNS_DIR / f"{run_id}.inventory.json"


def write_inventory(run_id: str, payload: dict[str, Any]) -> Path:
    path = inventory_path(run_id)
    safe = dict(payload)
    # Never persist secrets or credentials.
    for key in list(safe.keys()):
        if any(token in key.lower() for token in ("secret", "password", "token", "credential", "key")):
            if key.lower() not in {"modelid", "model_id", "runid", "run_id"}:
                safe.pop(key, None)
    safe["written_at"] = datetime.now(timezone.utc).isoformat()
    safe["contains_secrets"] = False
    path.write_text(json.dumps(safe, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path


def read_inventory_optional(run_id: str) -> dict[str, Any] | None:
    path = inventory_path(run_id)
    if not path.exists():
        return None
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def read_inventory(run_id: str) -> dict[str, Any]:
    inv = read_inventory_optional(run_id)
    if inv is None:
        raise SystemExit(f"No local run inventory at {inventory_path(run_id)}. Deploy first.")
    return inv


def price_card(manifest: dict[str, Any] | None = None) -> dict[str, Any]:
    """Single-source unmeasured estimate card (list prices reviewed 2026-12-24; no free-tier assumptions)."""
    manifest = manifest or load_manifest()
    frugal = manifest.get("frugal_defaults", {})
    single_run_items = {
        "agentcore_runtime_microvm": {
            "estimate_usd": 0.02,
            "notes": "Short bounded sessions; CPU scales to 0 during model I/O wait",
        },
        "agentcore_gateway": {
            "estimate_usd": 0.001,
            "unit": "$0.005 per 1,000 invocations (~12 calls)",
        },
        "agentcore_policy": {
            "estimate_usd": 0.001,
            "unit": "$0.000025 per authorization request (~12 checks)",
        },
        "bedrock_model_inference": {
            "estimate_usd": 0.002,
            "unit": "amazon.nova-lite-v1:0 (~10.4k input / ~0.8k output tokens at $0.06/$0.24 per 1M)",
            "notes": "Separately billed; pinned Nova Lite",
        },
        "cognito_user_pool_lite": {
            "estimate_usd": 0.0055,
            "unit": "$0.0055 per MAU (UserPoolTier: LITE, 1 demo user, list price before any free tier)",
        },
        "api_gateway_http_api": {
            "estimate_usd": 0.001,
            "unit": "$1.00 per million requests (<100 sandbox requests)",
        },
        "dynamodb_on_demand": {
            "estimate_usd": 0.001,
            "unit": "PAY_PER_REQUEST (~20 read/write units, <10 KB synthetic ledger)",
        },
        "lambda_and_logs": {
            "estimate_usd": 0.005,
            "notes": "2 short Python 3.12 Lambdas + 1-day retention CloudWatch LogGroups",
        },
    }
    total_single = round(sum(item["estimate_usd"] for item in single_run_items.values()), 4)

    return {
        "label": "estimate_unmeasured",
        "date": manifest.get("price_snapshot_date", "2026-12-24"),
        "currency": "USD",
        "target_under": manifest.get("estimate_target_usd", 1.0),
        "measured": False,
        "assumptions": [
            "One bounded sandbox run in us-west-2 with amazon.nova-lite-v1:0",
            "Harness Memory disabled; no NAT gateway; no Evaluations; no Browser/Code Interpreter",
            "Deploys serverless Web UI (API Gateway HTTP API + Cognito LITE tier) and DynamoDB On-Demand ledger",
            "About 3 harness invocations, ~12 Gateway tool calls, ~12 Policy authorizations",
            "Session stopped promptly; stack destroyed the same day",
            "List prices stated before any free tier or promotional credits",
        ],
        "single_run": {
            **single_run_items,
            "total_estimate_usd": total_single,
        },
        "idle_day": {
            "estimate_usd": 0.0,
            "notes": "All resources are pay-per-use serverless (HTTP API, Cognito LITE, Lambda, DynamoDB PAY_PER_REQUEST, AgentCore). Destroy promptly.",
        },
        "persistent_charges_if_not_destroyed": {
            "estimate_usd_per_day": 0.001,
            "notes": "Minimal DynamoDB item storage (<10 KB) and 1-day CloudWatch log retention if left deployed; $0.00 after verified destroy.",
        },
        "separately_billed": [
            "Amazon Bedrock model inference",
            "Amazon Cognito LITE tier MAU charges (list price $0.0055/MAU)",
            "Amazon API Gateway HTTP API requests",
            "Amazon DynamoDB On-Demand request units and storage",
            "Amazon CloudWatch logs/metrics if retained",
            "Data transfer (standard rates)",
        ],
        "excluded_by_default": excluded_from_frugal_defaults(frugal),
        "sources": [
            "https://aws.amazon.com/bedrock/agentcore/pricing/",
            "https://aws.amazon.com/cognito/pricing/",
        ],
    }


def require_aws_cli() -> None:
    if shutil.which("aws") is None:
        raise SystemExit("aws CLI not found. Install AWS CLI v2 before live sandbox steps.")


def json_out(data: Any) -> None:
    json.dump(data, sys.stdout, indent=2, sort_keys=True)
    sys.stdout.write("\n")
