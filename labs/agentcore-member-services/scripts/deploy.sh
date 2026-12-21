#!/usr/bin/env bash
# Deploy stage: sandbox-only CloudFormation apply with unique RunId.
# Requires explicit --sandbox-confirm yes-sandbox. Writes local inventory without secrets.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TEMPLATE="${ROOT}/infra/template.yaml"
BACKEND_DIR="${ROOT}/backend"
RUN_ID=""
REGION="us-west-2"
MODEL_ID="amazon.nova-lite-v1:0"
SANDBOX_CONFIRM=""
POLICY_MODE="ENFORCE"

usage() {
  cat <<EOF
Usage: $0 --run-id RUNID --sandbox-confirm yes-sandbox [--region us-west-2] [--model-id MODEL]

Deploys the Member Operations AgentCore sandbox stack. Refuses to proceed without
an explicit sandbox confirmation flag. Writes labs/agentcore-member-services/.runs/<RunId>.inventory.json
without secrets.
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --run-id) RUN_ID="$2"; shift 2 ;;
    --region) REGION="$2"; shift 2 ;;
    --model-id) MODEL_ID="$2"; shift 2 ;;
    --sandbox-confirm) SANDBOX_CONFIRM="$2"; shift 2 ;;
    --policy-mode) POLICY_MODE="$2"; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown arg: $1" >&2; usage; exit 2 ;;
  esac
done

if [[ -z "${RUN_ID}" ]]; then
  echo "ERROR: --run-id is required" >&2
  exit 2
fi
if [[ "${SANDBOX_CONFIRM}" != "yes-sandbox" ]]; then
  echo "ERROR: refusing deploy. Pass --sandbox-confirm yes-sandbox for an allowlisted sandbox account." >&2
  exit 2
fi
if ! command -v aws >/dev/null 2>&1; then
  echo "ERROR: aws CLI not found" >&2
  exit 2
fi
if ! command -v python3 >/dev/null 2>&1; then
  echo "ERROR: python3 not found" >&2
  exit 2
fi

STACK_NAME="$(python3 - <<PY
from pathlib import Path
import sys
sys.path.insert(0, "${ROOT}/scripts")
from common import ensure_run_id, stack_name
print(stack_name(ensure_run_id("${RUN_ID}")))
PY
)"

ACCOUNT_ID="$(aws sts get-caller-identity --query Account --output text)"
CALLER_ARN="$(aws sts get-caller-identity --query Arn --output text)"
echo "Deploying stack ${STACK_NAME} in ${REGION} (account ${ACCOUNT_ID})"
echo "Caller: ${CALLER_ARN}"
echo "Live status label: ready-for-sandbox-test (not live-verified by this repo)"

TMP_DIR="$(mktemp -d)"
trap 'rm -rf "${TMP_DIR}"' EXIT
ZIP_PATH="${TMP_DIR}/memberops-backend.zip"

# Package synthetic backend + fixtures into the Lambda zip (flat layout).
(
  cd "${BACKEND_DIR}"
  zip -q "${ZIP_PATH}" handler.py tools.py fixture_loader.py policy.py __init__.py
  cd "${ROOT}"
  zip -q -r "${ZIP_PATH}" fixtures
)

# Create / update stack with placeholder code, then update function code from zip.
PARAMS=(
  "ParameterKey=RunId,ParameterValue=${RUN_ID}"
  "ParameterKey=SandboxConfirm,ParameterValue=yes-sandbox"
  "ParameterKey=RegionPin,ParameterValue=${REGION}"
  "ParameterKey=ModelId,ParameterValue=${MODEL_ID}"
  "ParameterKey=PolicyEnforcementMode,ParameterValue=${POLICY_MODE}"
)

if aws cloudformation describe-stacks --stack-name "${STACK_NAME}" --region "${REGION}" >/dev/null 2>&1; then
  aws cloudformation update-stack \
    --stack-name "${STACK_NAME}" \
    --region "${REGION}" \
    --template-body "file://${TEMPLATE}" \
    --parameters "${PARAMS[@]}" \
    --capabilities CAPABILITY_NAMED_IAM \
    --tags Key=lab,Value=agentcore-member-services Key=run-id,Value="${RUN_ID}" \
    || true
  aws cloudformation wait stack-update-complete --stack-name "${STACK_NAME}" --region "${REGION}" || \
    aws cloudformation wait stack-create-complete --stack-name "${STACK_NAME}" --region "${REGION}" || true
else
  aws cloudformation create-stack \
    --stack-name "${STACK_NAME}" \
    --region "${REGION}" \
    --template-body "file://${TEMPLATE}" \
    --parameters "${PARAMS[@]}" \
    --capabilities CAPABILITY_NAMED_IAM \
    --tags Key=lab,Value=agentcore-member-services Key=run-id,Value="${RUN_ID}"
  aws cloudformation wait stack-create-complete --stack-name "${STACK_NAME}" --region "${REGION}"
fi

LAMBDA_NAME="$(aws cloudformation describe-stacks --stack-name "${STACK_NAME}" --region "${REGION}" \
  --query "Stacks[0].Outputs[?OutputKey=='LambdaName'].OutputValue" --output text)"
aws lambda update-function-code \
  --function-name "${LAMBDA_NAME}" \
  --zip-file "fileb://${ZIP_PATH}" \
  --region "${REGION}" >/dev/null
aws lambda wait function-updated-v2 --function-name "${LAMBDA_NAME}" --region "${REGION}" || true

DIGEST="$(python3 - <<PY
from pathlib import Path
import sys
sys.path.insert(0, "${ROOT}/scripts")
from common import template_digest
print(template_digest())
PY
)"

python3 - <<PY
import json, sys
sys.path.insert(0, "${ROOT}/scripts")
from common import write_inventory, template_digest
import subprocess

def out(key):
    return subprocess.check_output([
        "aws", "cloudformation", "describe-stacks",
        "--stack-name", "${STACK_NAME}",
        "--region", "${REGION}",
        "--query", f"Stacks[0].Outputs[?OutputKey=='{key}'].OutputValue",
        "--output", "text",
    ], text=True).strip()

resources = subprocess.check_output([
    "aws", "cloudformation", "list-stack-resources",
    "--stack-name", "${STACK_NAME}",
    "--region", "${REGION}",
    "--query", "StackResourceSummaries[].{LogicalId:LogicalResourceId,Type:ResourceType,PhysicalId:PhysicalResourceId,Status:ResourceStatus}",
    "--output", "json",
], text=True)

inventory = {
    "lab": "agentcore-member-services",
    "run_id": "${RUN_ID}",
    "stack_name": "${STACK_NAME}",
    "region": "${REGION}",
    "account_id_hash_hint": "${ACCOUNT_ID}"[-4:],
    "model_id": "${MODEL_ID}",
    "policy_mode": "${POLICY_MODE}",
    "template_digest_sha256": "${DIGEST}",
    "live_status_label": "ready-for-sandbox-test",
    "outputs": {
        "harness_arn": out("HarnessArn"),
        "harness_id": out("HarnessId"),
        "gateway_arn": out("GatewayArn"),
        "gateway_id": out("GatewayId"),
        "gateway_url": out("GatewayUrl"),
        "policy_engine_arn": out("PolicyEngineArn"),
        "policy_engine_id": out("PolicyEngineId"),
        "lambda_arn": out("LambdaArn"),
        "lambda_name": out("LambdaName"),
        "caller_role_arn": out("CallerRoleArn"),
    },
    "stack_resources": json.loads(resources),
}
path = write_inventory("${RUN_ID}", inventory)
print(f"Wrote inventory {path} (no secrets)")
PY

echo "Deploy complete for ${STACK_NAME}. Status remains ready-for-sandbox-test until you validate in-account."
