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
            if key.lower() not in {"modelid", "runid"}:
                safe.pop(key, None)
    safe["written_at"] = datetime.now(timezone.utc).isoformat()
    safe["contains_secrets"] = False
    path.write_text(json.dumps(safe, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path


def read_inventory(run_id: str) -> dict[str, Any]:
    path = inventory_path(run_id)
    if not path.exists():
        raise SystemExit(f"No local run inventory at {path}. Deploy first.")
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def price_card(manifest: dict[str, Any] | None = None) -> dict[str, Any]:
    """Unmeasured estimate card (list prices as of 2026-12-21)."""
    manifest = manifest or load_manifest()
    return {
        "label": "estimate_unmeasured",
        "date": manifest.get("price_snapshot_date", "2026-12-21"),
        "currency": "USD",
        "target_under": manifest.get("estimate_target_usd", 1.0),
        "measured": False,
        "assumptions": [
            "One bounded sandbox run in us-west-2 with amazon.nova-lite-v1:0",
            "Harness Memory disabled; no NAT gateway; no Evaluations; no Browser/Code Interpreter",
            "About 3 harness invocations, ~12 Gateway tool calls, ~12 Policy authorizations",
            "Lambda arm64/x86 short invocations for allowed tools only",
            "Session stopped promptly; stack destroyed the same day",
            "No free-tier or credit assumptions",
        ],
        "single_run": {
            "agentcore_runtime_microvm": {"estimate_usd": 0.08, "notes": "Short sessions; CPU scales to 0 during model I/O wait"},
            "agentcore_gateway": {"estimate_usd": 0.01, "unit": "$0.005 per 1,000 invocations"},
            "agentcore_policy": {"estimate_usd": 0.01, "unit": "$0.000025 per authorization request"},
            "bedrock_model_inference": {"estimate_usd": 0.15, "notes": "Separately billed; pinned Nova Lite"},
            "lambda_and_logs": {"estimate_usd": 0.02, "notes": "Synthetic tool backend + brief CloudWatch logs"},
            "total_estimate_usd": 0.27,
        },
        "idle_day": {
            "estimate_usd": 0.0,
            "notes": "No always-on managed Memory, no provisioned capacity, no NAT. Idle charge should be ~0 after destroy.",
        },
        "persistent_charges_if_not_destroyed": {
            "estimate_usd_per_day": 0.0,
            "notes": "Default stack has no persistent billable data plane. Destroy promptly; retained logs may incur CloudWatch storage.",
        },
        "separately_billed": [
            "Amazon Bedrock model inference",
            "Amazon CloudWatch logs/metrics if retained",
            "Data transfer (standard rates)",
        ],
        "excluded_by_default": [
            "NAT Gateway",
            "Hosted UI",
            "Durable database",
            "Managed Memory",
            "Continuous Evaluations",
            "Provisioned capacity",
            "Paid model fallback",
        ],
        "source": "https://aws.amazon.com/bedrock/agentcore/pricing/",
    }


def require_aws_cli() -> None:
    if shutil.which("aws") is None:
        raise SystemExit("aws CLI not found. Install AWS CLI v2 before live sandbox steps.")


def json_out(data: Any) -> None:
    json.dump(data, sys.stdout, indent=2, sort_keys=True)
    sys.stdout.write("\n")
