#!/usr/bin/env bash
# Destroy & verify: delete run-owned stack and independently confirm inventory is gone.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RUN_ID=""
REGION=""
SKIP_VERIFY=0

usage() {
  cat <<EOF
Usage: $0 --run-id RUNID [--region REGION]

Stops lab use by deleting the CloudFormation stack for this RunId, waits for
terminal state, then independently verifies no inventory resources remain.
Fails loudly if anything remains. Does not delete unowned/shared account resources.
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --run-id) RUN_ID="$2"; shift 2 ;;
    --region) REGION="$2"; shift 2 ;;
    --skip-verify) SKIP_VERIFY=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown arg: $1" >&2; usage; exit 2 ;;
  esac
done

if [[ -z "${RUN_ID}" ]]; then
  echo "ERROR: --run-id is required" >&2
  exit 2
fi
if ! command -v aws >/dev/null 2>&1; then
  echo "ERROR: aws CLI not found" >&2
  exit 2
fi

INV="${ROOT}/.runs/${RUN_ID}.inventory.json"
if [[ ! -f "${INV}" ]]; then
  echo "ERROR: missing inventory ${INV}. Cannot verify cleanup without a run inventory." >&2
  exit 2
fi

STACK_NAME="$(python3 - <<PY
import json
print(json.load(open("${INV}"))["stack_name"])
PY
)"
REGION="${REGION:-$(python3 - <<PY
import json
print(json.load(open("${INV}"))["region"])
PY
)}"

echo "Destroying stack ${STACK_NAME} in ${REGION} for run ${RUN_ID}"
echo "Live status remains: ready-for-sandbox-test until an operator records live verification."

if aws cloudformation describe-stacks --stack-name "${STACK_NAME}" --region "${REGION}" >/dev/null 2>&1; then
  aws cloudformation delete-stack --stack-name "${STACK_NAME}" --region "${REGION}"
  echo "Waiting for stack delete..."
  if ! aws cloudformation wait stack-delete-complete --stack-name "${STACK_NAME}" --region "${REGION}"; then
    echo "ERROR: stack did not reach DELETE_COMPLETE" >&2
    aws cloudformation describe-stacks --stack-name "${STACK_NAME}" --region "${REGION}" || true
    exit 1
  fi
else
  echo "Stack already absent (treat as deleted)."
fi

if [[ "${SKIP_VERIFY}" -eq 1 ]]; then
  echo "Skipping independent verify (--skip-verify)."
  exit 0
fi

python3 - <<PY
import json, subprocess, sys

inv = json.load(open("${INV}"))
region = "${REGION}"
remaining = []

# Independent checks against physical IDs recorded at deploy time.
checks = []
outputs = inv.get("outputs", {})
lambda_name = outputs.get("lambda_name")
if lambda_name:
    proc = subprocess.run(
        ["aws", "lambda", "get-function", "--function-name", lambda_name, "--region", region],
        capture_output=True, text=True,
    )
    if proc.returncode == 0:
        remaining.append({"type": "AWS::Lambda::Function", "id": lambda_name})
    checks.append({"resource": lambda_name, "absent": proc.returncode != 0})

# Stack must be gone
proc = subprocess.run(
    ["aws", "cloudformation", "describe-stacks", "--stack-name", inv["stack_name"], "--region", region],
    capture_output=True, text=True,
)
stack_absent = proc.returncode != 0 or "does not exist" in (proc.stderr + proc.stdout)
checks.append({"resource": inv["stack_name"], "absent": stack_absent})
if not stack_absent:
    remaining.append({"type": "AWS::CloudFormation::Stack", "id": inv["stack_name"]})

# Role names from inventory resources when present
for item in inv.get("stack_resources", []):
    if item.get("Type") == "AWS::IAM::Role" and item.get("PhysicalId"):
        role = item["PhysicalId"]
        proc = subprocess.run(
            ["aws", "iam", "get-role", "--role-name", role],
            capture_output=True, text=True,
        )
        if proc.returncode == 0:
            remaining.append({"type": "AWS::IAM::Role", "id": role})
        checks.append({"resource": role, "absent": proc.returncode != 0})

receipt = {
    "stage": "Destroy & verify",
    "run_id": inv["run_id"],
    "stack_name": inv["stack_name"],
    "region": region,
    "label": "LIVE destroy receipt (operator-run)",
    "live_verified_by_repo": False,
    "checks": checks,
    "remaining": remaining,
    "clean": len(remaining) == 0,
}
print(json.dumps(receipt, indent=2, sort_keys=True))
if remaining:
    print("ERROR: resources remain after destroy; cleanup is NOT clean.", file=sys.stderr)
    sys.exit(1)
print("Destroy verified clean against local run inventory.", file=sys.stderr)
PY

# Retain inventory for audit; mark destroyed
python3 - <<PY
import json
from pathlib import Path
from datetime import datetime, timezone
path = Path("${INV}")
data = json.loads(path.read_text())
data["destroyed_at"] = datetime.now(timezone.utc).isoformat()
data["destroy_verified_clean"] = True
path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")
PY
