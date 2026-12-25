#!/usr/bin/env python3
"""Zero-credential AWS Data & AI research, schema, pricing, and lab audit CLI.

Powers the repo-local Agent Skills in `.agents/skills/` without requiring an AWS
account or incurring any cloud spend. Uses only Python stdlib + local cfn-lint
schemas + public AWS RSS/pricing feeds when explicitly requested.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
LABS_DIR = REPO_ROOT / "labs"

WHATS_NEW_RSS_URL = "https://aws.amazon.com/about-aws/whats-new/recent/feed/"
BULK_PRICING_INDEX_URL = "https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/index.json"

DATA_AI_KEYWORDS = (
    "bedrock",
    "agentcore",
    "nova",
    "sagemaker",
    "s3 vectors",
    "s3 tables",
    "s3 metadata",
    "aurora dsql",
    "dsql",
    "athena",
    "glue",
    "iceberg",
    "lake formation",
    "datazone",
    "clean rooms",
    "automated reasoning",
    "data automation",
    "guardrail",
    "knowledge base",
    "durable function",
    "strands",
    "kiro",
    "mcp",
    "vector",
    "prompt router",
    "inference profile",
    "kinesis",
    "eventbridge pipes",
    "step functions",
    "redshift",
    "opensearch",
)

FREE_TIER_CLAIM_RE = re.compile(
    r"(?<!no )(?<!before any )(?<!without )\b(?:covered by(?: the)? free[- ]tier|using(?: the)? free[- ]tier|under(?: the)? free[- ]tier|0-cost at 1|zero-cost tier|always free)\b",
    re.IGNORECASE,
)
ACCOUNT_ID_RE = re.compile(r"arn:aws[^:]*:[^:]*:[^:]*:(\d{12}):")
ALLOWED_EXAMPLE_ACCOUNTS = {"123456789012", "111122223333", "000000000000", "999999999999"}


def parse_whats_new_rss(xml_text: str, *, topic: str = "data-ai", limit: int = 20) -> list[dict[str, Any]]:
    """Parse AWS What's New RSS XML and filter by Data & AI relevance."""
    root = ET.fromstring(xml_text)
    items: list[dict[str, Any]] = []
    for item in root.findall("./channel/item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        pub_date = (item.findtext("pubDate") or "").strip()
        desc = re.sub(r"<[^>]+>", " ", (item.findtext("description") or "")).strip()
        desc = re.sub(r"\s+", " ", desc)
        haystack = f"{title} {desc}".lower()
        matched_keywords = sorted({kw for kw in DATA_AI_KEYWORDS if kw in haystack})
        if topic == "data-ai" and not matched_keywords:
            continue
        items.append(
            {
                "title": title,
                "link": link,
                "pub_date": pub_date,
                "matched_keywords": matched_keywords,
                "summary": desc[:260] + ("..." if len(desc) > 260 else ""),
            }
        )
        if len(items) >= limit:
            break
    return items


def cmd_whats_new(args: argparse.Namespace) -> int:
    if args.offline_xml:
        xml_text = Path(args.offline_xml).read_text(encoding="utf-8")
        source = str(args.offline_xml)
    else:
        req = urllib.request.Request(
            WHATS_NEW_RSS_URL,
            headers={"User-Agent": "aws-labs-research-cli/1.0"},
        )
        with urllib.request.urlopen(req, timeout=20) as resp:  # noqa: S310
            xml_text = resp.read().decode("utf-8", errors="replace")
        source = WHATS_NEW_RSS_URL
    items = parse_whats_new_rss(xml_text, topic=args.topic, limit=args.limit)
    out = {
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "source": source,
        "topic": args.topic,
        "count": len(items),
        "items": items,
    }
    print(json.dumps(out, indent=2))
    return 0


def cmd_cfn_schema(args: argparse.Namespace) -> int:
    try:
        from cfnlint.schema.manager import PROVIDER_SCHEMA_MANAGER
    except ImportError as exc:
        print(f"ERROR: cfn-lint is required for cfn-schema ({exc})", file=sys.stderr)
        return 2

    region = args.region
    if args.search:
        prefix = args.search.lower()
        matches = [
            t
            for t in sorted(PROVIDER_SCHEMA_MANAGER.get_resource_types(region))
            if prefix in t.lower()
        ]
        print(json.dumps({"region": region, "query": args.search, "count": len(matches), "types": matches}, indent=2))
        return 0

    if not args.resource_type:
        print("ERROR: provide a ResourceType (e.g. AWS::S3Vectors::Index) or --search <prefix>", file=sys.stderr)
        return 2

    schema = PROVIDER_SCHEMA_MANAGER.get_resource_schema(region, args.resource_type).schema
    if args.full:
        print(json.dumps(schema, indent=2))
        return 0

    summary = {
        "region": region,
        "typeName": schema.get("typeName", args.resource_type),
        "description": schema.get("description", ""),
        "required": schema.get("required", []),
        "readOnlyProperties": schema.get("readOnlyProperties", []),
        "primaryIdentifier": schema.get("primaryIdentifier", []),
        "properties": {
            k: {
                "type": v.get("type") or v.get("$ref") or "complex",
                "enum": v.get("enum"),
                "pattern": v.get("pattern"),
                "description": (v.get("description") or "")[:140],
            }
            for k, v in sorted(schema.get("properties", {}).items())
        },
    }
    print(json.dumps(summary, indent=2))
    return 0


def cmd_pricing_fetch(args: argparse.Namespace) -> int:
    url = BULK_PRICING_INDEX_URL
    req = urllib.request.Request(url, headers={"User-Agent": "aws-labs-research-cli/1.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:  # noqa: S310
        index = json.loads(resp.read().decode("utf-8"))
    offers = index.get("offers", {})
    query = (args.service or "").lower()
    matched = {
        code: {
            "offerCode": info.get("offerCode"),
            "currentVersionUrl": f"https://pricing.us-east-1.amazonaws.com{info.get('currentVersionUrl', '')}",
            "currentRegionIndexUrl": f"https://pricing.us-east-1.amazonaws.com{info.get('currentRegionIndexUrl', '')}",
        }
        for code, info in sorted(offers.items())
        if not query or query in code.lower()
    }
    print(
        json.dumps(
            {
                "publicationDate": index.get("publicationDate"),
                "query": args.service or "*",
                "count": len(matched),
                "offers": dict(list(matched.items())[: args.limit]),
            },
            indent=2,
        )
    )
    return 0


def audit_lab_dir(lab_dir: Path) -> dict[str, Any]:
    """Audit a single lab directory against aws-labs quality and frugality rules."""
    findings: list[str] = []
    warnings: list[str] = []
    manifest_path = lab_dir / "manifest.json"
    template_path = lab_dir / "infra" / "template.yaml"
    readme_path = lab_dir / "README.md"

    result: dict[str, Any] = {
        "slug": lab_dir.name,
        "has_manifest": manifest_path.exists(),
        "has_template": template_path.exists(),
        "has_readme": readme_path.exists(),
        "template_digest_sha256": None,
        "findings": findings,
        "warnings": warnings,
        "ok": True,
    }

    if not manifest_path.exists():
        findings.append("Missing manifest.json")
    else:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        result["version"] = manifest.get("version")
        result["status"] = manifest.get("status")
        result["evidence_tier"] = manifest.get("evidence_tier")
        result["industry"] = manifest.get("industry") or manifest.get("scenario")
        result["services"] = manifest.get("aws_services", [])
        result["price_snapshot_date"] = manifest.get("price_snapshot_date")
        for req_key in ("slug", "title", "version", "status", "price_snapshot_date", "estimate_target_usd", "frugal_defaults"):
            if req_key not in manifest:
                findings.append(f"manifest.json missing required key: {req_key}")
        frugal = manifest.get("frugal_defaults", {})
        if frugal.get("nat_gateway") is True:
            findings.append("frugal_defaults.nat_gateway must be false")
        if frugal.get("provisioned_capacity") is True:
            findings.append("frugal_defaults.provisioned_capacity must be false")

    if not template_path.exists():
        findings.append("Missing infra/template.yaml")
    else:
        raw_tpl = template_path.read_text(encoding="utf-8")
        result["template_digest_sha256"] = hashlib.sha256(template_path.read_bytes()).hexdigest()
        if "\u2014" in raw_tpl or "\u2013" in raw_tpl:
            findings.append("infra/template.yaml contains forbidden em-dash or en-dash")
        for match in ACCOUNT_ID_RE.finditer(raw_tpl):
            if match.group(1) not in ALLOWED_EXAMPLE_ACCOUNTS:
                findings.append(f"Potential real AWS account ID in template: *{match.group(1)[-4:]}")
        if "AWS::EC2::NatGateway" in raw_tpl:
            findings.append("Template declares AWS::EC2::NatGateway (violates frugal defaults)")
        if "SandboxConfirm" not in raw_tpl:
            findings.append("Template missing SandboxConfirm parameter guard")

        # Run cfn-lint with standard parameters using current Python interpreter
        cfn_cmd = [
            sys.executable,
            "-c",
            "import sys; from cfnlint.runner import main; sys.exit(main())",
            str(template_path),
            "--regions",
            "us-west-2",
            "--parameters",
            "RunId=AuditRun01",
            "SandboxConfirm=yes-sandbox",
        ]
        if "CallerPrincipalArn:" in raw_tpl:
            cfn_cmd.append("CallerPrincipalArn=arn:aws:iam::123456789012:role/SandboxOperator")
        proc = subprocess.run(cfn_cmd, capture_output=True, text=True, check=False)
        combined = (proc.stdout + "\n" + proc.stderr).strip()
        hard = [
            line
            for line in combined.splitlines()
            if re.search(r"\b(E\d{4}|W1031)\b", line)
        ]
        if hard:
            findings.append(f"cfn-lint failed ({len(hard)} issues): {hard[0]}")

    if readme_path.exists():
        readme_text = readme_path.read_text(encoding="utf-8")
        if FREE_TIER_CLAIM_RE.search(readme_text):
            findings.append("README.md contains free-tier assumption wording (forbidden by LIFECYCLE.md)")

    # Check standard lifecycle scripts
    for script in ("plan.py", "deploy.py", "validate.py", "destroy.py"):
        if not (lab_dir / "scripts" / script).exists():
            findings.append(f"Missing scripts/{script}")

    result["ok"] = len(findings) == 0
    return result


def cmd_lab_audit(args: argparse.Namespace) -> int:
    labs_root = Path(args.labs_dir)
    lab_dirs = sorted(p for p in labs_root.iterdir() if p.is_dir() and not p.name.startswith("."))
    reports = [audit_lab_dir(d) for d in lab_dirs]
    passed = sum(1 for r in reports if r["ok"])
    summary = {
        "audited_at": datetime.now(timezone.utc).isoformat(),
        "labs_total": len(reports),
        "labs_passed": passed,
        "labs_failed": len(reports) - passed,
        "reports": reports,
    }
    print(json.dumps(summary, indent=2))
    if args.strict and passed != len(reports):
        return 1
    return 0


def cmd_pricing_audit(args: argparse.Namespace) -> int:
    labs_root = Path(args.labs_dir)
    lab_dirs = sorted(p for p in labs_root.iterdir() if p.is_dir() and not p.name.startswith("."))
    cards: list[dict[str, Any]] = []
    issues: list[str] = []

    for d in lab_dirs:
        plan_script = d / "scripts" / "plan.py"
        if not plan_script.exists():
            issues.append(f"{d.name}: missing scripts/plan.py")
            continue
        proc = subprocess.run(
            [sys.executable, str(plan_script), "--run-id", "PriceAudit01"],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            issues.append(f"{d.name}: plan.py failed ({proc.stderr.strip()[:120]})")
            continue
        plan = json.loads(proc.stdout)
        pc = plan.get("price_card", {})
        blob = json.dumps(pc)
        if FREE_TIER_CLAIM_RE.search(blob):
            issues.append(f"{d.name}: price_card assumes free tier")
        single_map = pc.get("single_run") or {}
        single_total = single_map.get("total_estimate_usd")
        line_items_sum = round(
            sum(
                float(v["estimate_usd"])
                for k, v in single_map.items()
                if k != "total_estimate_usd" and isinstance(v, dict) and "estimate_usd" in v
            ),
            6,
        )
        if single_total is not None and abs(line_items_sum - float(single_total)) > 1e-5:
            issues.append(
                f"{d.name}: single_run line items sum ({line_items_sum}) != total_estimate_usd ({single_total})"
            )
        target_under = pc.get("target_under")
        if single_total is not None and target_under is not None and float(single_total) > float(target_under):
            issues.append(f"{d.name}: single_run ({single_total}) exceeds target_under ({target_under})")
        idle = (pc.get("idle_day") or {}).get("estimate_usd")
        cards.append(
            {
                "slug": d.name,
                "price_date": pc.get("date"),
                "measured": pc.get("measured"),
                "single_run_estimate_usd": single_total,
                "line_items_sum_usd": line_items_sum,
                "idle_day_estimate_usd": idle,
                "target_under_usd": target_under,
            }
        )
        if idle is not None and float(idle) > 0.05:
            issues.append(f"{d.name}: idle_day estimate ${idle} exceeds frugal threshold ($0.05)")

    print(
        json.dumps(
            {
                "audited_at": datetime.now(timezone.utc).isoformat(),
                "lab_count": len(cards),
                "issues": issues,
                "passed": len(issues) == 0,
                "price_cards": cards,
            },
            indent=2,
        )
    )
    return 0 if not issues else 1


def cmd_generate_matrix(args: argparse.Namespace) -> int:
    """Generate a digest-bound docs/LAB_MATRIX.md directly from lab manifests, templates, and plan.py."""
    labs_root = Path(args.labs_dir)
    lab_dirs = sorted(p for p in labs_root.iterdir() if p.is_dir() and not p.name.startswith("."))
    lines = [
        "# Verified Lab Matrix (Auto-Generated)",
        "",
        "Generated directly from each lab's `manifest.json`, `infra/template.yaml` SHA-256 digest, and `scripts/plan.py` price card (`python tools/aws_research.py generate-matrix`). Zero hand-copied numbers.",
        "",
        "| Lab | Industry | Version | Evidence Tier | CFN Resources | Template SHA-256 (12) | Est. Single Run | Idle Day | Price Date |",
        "| --- | --- | --- | --- | ---: | --- | ---: | ---: | --- |",
    ]
    for d in lab_dirs:
        manifest = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
        tpl = d / "infra" / "template.yaml"
        raw = tpl.read_text(encoding="utf-8")
        digest = hashlib.sha256(tpl.read_bytes()).hexdigest()[:12]
        res_count = len(re.findall(r"^\s+Type:\s*AWS::", raw, flags=re.MULTILINE))
        plan_out = subprocess.check_output(
            [sys.executable, str(d / "scripts" / "plan.py"), "--run-id", "MatrixGen01"],
            text=True,
        )
        pc = json.loads(plan_out).get("price_card", {})
        single = (pc.get("single_run") or {}).get("total_estimate_usd", 0.0)
        idle = (pc.get("idle_day") or {}).get("estimate_usd", 0.0)
        industry = manifest.get("industry") or manifest.get("scenario", "")
        lines.append(
            f"| [{d.name}](../labs/{d.name}/README.md) | {industry} | `{manifest.get('version')}` | "
            f"`{manifest.get('evidence_tier')}` | {res_count} | `{digest}` | `${single:.4f}` | `${idle:.2f}` | {pc.get('date')} |"
        )
    lines.extend(
        [
            "",
            "All price figures are unmeasured list-price estimates before any free tier or credits.",
            "",
        ]
    )
    content = "\n".join(lines)
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(content, encoding="utf-8")
        print(json.dumps({"generated": str(out_path), "lab_count": len(lab_dirs)}, indent=2))
    else:
        print(content)
    return 0


def cmd_scaffold(args: argparse.Namespace) -> int:
    """Scaffold a cfn-lint-clean, lifecycle-compliant starter lab under --out-dir."""
    slug = args.slug.strip().lower()
    if not re.match(r"^[a-z][a-z0-9-]{2,40}$", slug):
        print(f"ERROR: invalid slug '{slug}' (use lowercase letters, digits, hyphens).", file=sys.stderr)
        return 2

    target_dir = Path(args.out_dir) / slug
    if target_dir.exists() and not args.force:
        print(f"ERROR: {target_dir} already exists (pass --force to overwrite).", file=sys.stderr)
        return 2

    prefix = re.sub(r"[^a-z]", "", slug)[:6] or "awslab"
    services = [s.strip() for s in args.services.split(",") if s.strip()] or ["AWS Lambda", "Amazon CloudWatch Logs"]
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    for sub in ("infra", "src", "fixtures", "scripts", "tests"):
        (target_dir / sub).mkdir(parents=True, exist_ok=True)

    manifest = {
        "slug": slug,
        "title": args.title,
        "version": "0.1.0",
        "industry": args.industry,
        "aws_services": services,
        "status": "offline-validated",
        "evidence_tier": "offline_validated",
        "live_verified": False,
        "scenario": f"{args.industry} synthetic prototype",
        "region_default": "us-west-2",
        "template": "infra/template.yaml",
        "price_snapshot_date": today,
        "estimate_target_usd": 0.05,
        "estimate_measured": False,
        "frugal_defaults": {
            "nat_gateway": False,
            "hosted_ui": False,
            "durable_database": False,
            "managed_memory": False,
            "continuous_evaluations": False,
            "provisioned_capacity": False,
            "paid_fallback": False,
        },
        "sources_reviewed": ["https://docs.aws.amazon.com/"],
        "known_limitations": ["Scaffolded starter lab; offline validated only with $0 AWS spend."],
    }
    (target_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    template_yaml = f"""AWSTemplateFormatVersion: "2010-09-09"
Description: >
  Frugal prototype lab for {args.title} ({args.industry}). Zero NAT, zero idle compute.

Metadata:
  LabSlug: {slug}
  LabVersion: "0.1.0"
  PriceSnapshotDate: "{today}"
  EvidenceTier: offline_validated

Parameters:
  RunId:
    Type: String
    AllowedPattern: "^[A-Za-z][A-Za-z0-9]{{2,23}}$"
  SandboxConfirm:
    Type: String
    AllowedValues: ["yes-sandbox"]
  RegionPin:
    Type: String
    Default: us-west-2
    AllowedValues: [us-west-2, us-east-1]

Conditions:
  IsSandboxConfirmed: !Equals [!Ref SandboxConfirm, "yes-sandbox"]

Resources:
  LabRole:
    Type: AWS::IAM::Role
    Condition: IsSandboxConfirmed
    Properties:
      RoleName: !Sub "{prefix}-role-${{RunId}}"
      AssumeRolePolicyDocument:
        Version: "2012-10-17"
        Statement:
          - Effect: Allow
            Principal:
              Service: lambda.amazonaws.com
            Action: sts:AssumeRole
      ManagedPolicyArns:
        - arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole

  LabLogGroup:
    Type: AWS::Logs::LogGroup
    Condition: IsSandboxConfirmed
    Properties:
      LogGroupName: !Sub "/aws/lambda/{prefix}-fn-${{RunId}}"
      RetentionInDays: 1

  LabFunction:
    Type: AWS::Lambda::Function
    Condition: IsSandboxConfirmed
    DependsOn: LabLogGroup
    Properties:
      FunctionName: !Sub "{prefix}-fn-${{RunId}}"
      Runtime: python3.12
      Handler: handler.lambda_handler
      Role: !GetAtt LabRole.Arn
      Timeout: 15
      MemorySize: 128
      Code:
        ZipFile: |
          def lambda_handler(event, context):
              return {{"ok": True}}

Outputs:
  LabFunctionName:
    Condition: IsSandboxConfirmed
    Value: !Ref LabFunction
"""
    (target_dir / "infra" / "template.yaml").write_text(template_yaml, encoding="utf-8")
    (target_dir / "fixtures" / "sample.json").write_text(
        json.dumps({"scenario": args.industry, "allow_input": {"valid": True}, "deny_input": {"valid": False}}, indent=2) + "\n",
        encoding="utf-8",
    )
    (target_dir / "src" / "handler.py").write_text(
        '"""Starter dual-mode handler for scaffolded lab."""\n\n'
        "def evaluate_case(payload: dict) -> dict:\n"
        '    ok = bool(payload.get("valid"))\n'
        '    return {"allowed": ok, "decision": "ALLOW" if ok else "DENY"}\n\n'
        "def lambda_handler(event: dict, _context: object) -> dict:\n"
        "    return evaluate_case(event)\n",
        encoding="utf-8",
    )
    (target_dir / "README.md").write_text(
        f"# {args.title}\n\n**Status: offline validated (`{today}`, zero AWS spend).**\n\n"
        f"**Industry scenario:** {args.industry}.\n\n"
        "## Price card (estimate, unmeasured on invoice)\n\n"
        f"List prices reviewed **{today}** before any free tier or credits.\n\n"
        "| Scope | Estimate (USD) |\n| --- | --- |\n| Single bounded run | ~0.002 |\n| Idle day | ~0.00 |\n",
        encoding="utf-8",
    )
    (target_dir / "scripts" / "plan.py").write_text(
        "#!/usr/bin/env python3\nfrom __future__ import annotations\nimport sys\nfrom pathlib import Path\n"
        "LAB_ROOT = Path(__file__).resolve().parent.parent\n"
        "for _p in (LAB_ROOT.parent.parent, Path.cwd()):\n"
        "    if (_p / 'shared').is_dir() and str(_p) not in sys.path: sys.path.insert(0, str(_p))\n"
        "from shared.aws_labs_core.lab_cli import run_plan_cli\n"
        'if __name__ == "__main__":\n'
        f'    raise SystemExit(run_plan_cli(LAB_ROOT, stack_prefix="{prefix}", '
        f'price_card={{"label": "estimate_unmeasured", "date": "{today}", "currency": "USD", "target_under": 0.05, "measured": False, '
        '"single_run": {"lambda_and_logs": {"estimate_usd": 0.002}, "total_estimate_usd": 0.002}, '
        '"idle_day": {"estimate_usd": 0.0}, "persistent_charges_if_not_destroyed": {"estimate_usd_per_day": 0.0}}, '
        'permissions_summary=["LabRole: scoped CloudWatch Logs"], '
        'short_lived_resources=["AWS::Lambda::Function", "AWS::Logs::LogGroup", "AWS::IAM::Role"], '
        'could_incur_charges=["Lambda & CloudWatch Logs"]))\n',
        encoding="utf-8",
    )
    (target_dir / "scripts" / "deploy.py").write_text(
        "#!/usr/bin/env python3\nfrom __future__ import annotations\nimport sys\nfrom pathlib import Path\n"
        "LAB_ROOT = Path(__file__).resolve().parent.parent\n"
        "for _p in (LAB_ROOT.parent.parent, Path.cwd()):\n"
        "    if (_p / 'shared').is_dir() and str(_p) not in sys.path: sys.path.insert(0, str(_p))\n"
        "from shared.aws_labs_core.lab_cli import run_deploy_cli\n"
        'if __name__ == "__main__":\n'
        f'    raise SystemExit(run_deploy_cli(LAB_ROOT, stack_prefix="{prefix}", lambda_output_keys=("LabFunctionName",)))\n',
        encoding="utf-8",
    )
    (target_dir / "scripts" / "validate.py").write_text(
        "#!/usr/bin/env python3\nfrom __future__ import annotations\nimport sys\nfrom pathlib import Path\n"
        "LAB_ROOT = Path(__file__).resolve().parent.parent\n"
        "sys.path.insert(0, str(LAB_ROOT))\n"
        "for _p in (LAB_ROOT.parent.parent, Path.cwd()):\n"
        "    if (_p / 'shared').is_dir() and str(_p) not in sys.path: sys.path.insert(0, str(_p))\n"
        "from shared.aws_labs_core.lab_cli import run_validate_cli\n"
        "from src.handler import evaluate_case\n"
        'if __name__ == "__main__":\n'
        '    raise SystemExit(run_validate_cli(LAB_ROOT, offline_runner=lambda _r: ['
        '{"id": "positive_allow", "pass": evaluate_case({"valid": True})["allowed"] is True}, '
        '{"id": "negative_deny", "pass": evaluate_case({"valid": False})["allowed"] is False}], '
        'negative_control_desc="Invalid input explicitly denied"))\n',
        encoding="utf-8",
    )
    (target_dir / "scripts" / "destroy.py").write_text(
        "#!/usr/bin/env python3\nfrom __future__ import annotations\nimport sys\nfrom pathlib import Path\n"
        "LAB_ROOT = Path(__file__).resolve().parent.parent\n"
        "for _p in (LAB_ROOT.parent.parent, Path.cwd()):\n"
        "    if (_p / 'shared').is_dir() and str(_p) not in sys.path: sys.path.insert(0, str(_p))\n"
        "from shared.aws_labs_core.lab_cli import run_destroy_cli\n"
        'if __name__ == "__main__":\n'
        f'    raise SystemExit(run_destroy_cli(LAB_ROOT, stack_prefix="{prefix}"))\n',
        encoding="utf-8",
    )
    (target_dir / "tests" / "test_lab.py").write_text(
        "from __future__ import annotations\nimport sys\nfrom pathlib import Path\n"
        "LAB_ROOT = Path(__file__).resolve().parent.parent\n"
        "sys.path.insert(0, str(LAB_ROOT))\n"
        "from src.handler import evaluate_case\n\n"
        "def test_positive_and_negative_controls() -> None:\n"
        '    assert evaluate_case({"valid": True})["allowed"] is True\n'
        '    assert evaluate_case({"valid": False})["allowed"] is False\n',
        encoding="utf-8",
    )

    print(json.dumps({"scaffolded": str(target_dir), "slug": slug, "services": services}, indent=2))
    return 0


def cmd_radar_diff(args: argparse.Namespace) -> int:
    """Compare cfn-lint Data & AI resource schemas against existing labs to find net-new lab candidates."""
    from cfnlint.schema import PROVIDER_SCHEMA_MANAGER

    labs_root = Path(args.labs_dir)
    covered_types: set[str] = set()
    for tpl in sorted(labs_root.glob("*/infra/template.yaml")):
        raw = tpl.read_text(encoding="utf-8")
        for match in re.findall(r"^\s+Type:\s*(AWS::[A-Za-z0-9]+::[A-Za-z0-9]+)", raw, flags=re.MULTILINE):
            covered_types.add(match)

    focus_prefixes = (
        "AWS::Bedrock::",
        "AWS::BedrockAgentCore::",
        "AWS::S3Tables::",
        "AWS::S3Vectors::",
        "AWS::DSQL::",
        "AWS::CleanRooms::",
    )
    all_cfn = sorted(PROVIDER_SCHEMA_MANAGER.get_resource_types(args.region))
    focus_cfn = [t for t in all_cfn if t.startswith(focus_prefixes)]
    uncovered = [t for t in focus_cfn if t not in covered_types]
    covered_focus = [t for t in focus_cfn if t in covered_types]

    payload = {
        "region": args.region,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "focus_prefixes": list(focus_prefixes),
        "focus_cfn_total": len(focus_cfn),
        "covered_count": len(covered_focus),
        "uncovered_count": len(uncovered),
        "coverage_pct": round((len(covered_focus) / max(len(focus_cfn), 1)) * 100.0, 1),
        "covered_types": covered_focus,
        "uncovered_candidates": uncovered,
    }
    if args.markdown_out:
        md_lines = [
            f"# AWS Data & AI CloudFormation Coverage Radar ({payload['generated_at'][:10]})",
            "",
            f"- **Covered flagship Data & AI CFN types:** {payload['covered_count']} / {payload['focus_cfn_total']} ({payload['coverage_pct']}%)",
            f"- **Net-new uncovered candidate types:** {payload['uncovered_count']}",
            "",
            "## Net-New Candidate Resource Types (Not Yet Prototyped)",
            "",
        ]
        for t in uncovered[:40]:
            md_lines.append(f"- `{t}`")
        Path(args.markdown_out).write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    print(json.dumps(payload, indent=2))
    return 0


def cmd_price_drift(args: argparse.Namespace) -> int:
    """Audit pricing/us-west-2.json freshness, catalog alignment, and optional live Bulk Price List reachability."""
    catalog_path = REPO_ROOT / "pricing" / "us-west-2.json"
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    snap_str = str(catalog.get("snapshot_date", ""))
    max_age = int(catalog.get("max_age_days", 30))
    today = datetime.now(timezone.utc).date()
    issues: list[str] = []

    try:
        snap_date = datetime.strptime(snap_str, "%Y-%m-%d").date()
        age_days = (today - snap_date).days
        if age_days > max_age:
            issues.append(f"pricing/us-west-2.json snapshot_date ({snap_str}) is {age_days} days old (max {max_age})")
    except ValueError:
        age_days = -1
        issues.append(f"Invalid snapshot_date in pricing/us-west-2.json: {snap_str!r}")

    labs_root = Path(args.labs_dir)
    lab_dates: dict[str, str] = {}
    for d in sorted(p for p in labs_root.iterdir() if p.is_dir() and not p.name.startswith(".")):
        mf = d / "manifest.json"
        if not mf.exists():
            continue
        m = json.loads(mf.read_text(encoding="utf-8"))
        ldate = str(m.get("price_snapshot_date", ""))
        lab_dates[d.name] = ldate
        if ldate != snap_str:
            issues.append(f"{d.name}: price_snapshot_date ({ldate}) differs from pricing/us-west-2.json ({snap_str})")

    live_check: dict[str, Any] = {"checked": False}
    if args.live_index:
        try:
            with urllib.request.urlopen(BULK_PRICING_INDEX_URL, timeout=15) as resp:
                idx = json.loads(resp.read().decode("utf-8"))
            offers = idx.get("offers", {})
            tracked = ["AmazonBedrock", "AmazonS3", "AmazonDynamoDB", "AWSLambda", "AmazonAthena", "AmazonCognito"]
            present = {s: (s in offers) for s in tracked}
            live_check = {"checked": True, "publication_date": idx.get("publicationDate"), "tracked_offers": present}
        except Exception as exc:  # noqa: BLE001
            live_check = {"checked": True, "error": str(exc)}

    out = {
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "snapshot_date": snap_str,
        "age_days": age_days,
        "max_age_days": max_age,
        "lab_count": len(lab_dates),
        "live_index_check": live_check,
        "passed": len(issues) == 0,
        "issues": issues,
    }
    print(json.dumps(out, indent=2))
    return 0 if not issues else 1


def cmd_claim_audit(args: argparse.Namespace) -> int:
    """Verify every lab's evidence tier is honestly bound to its template SHA-256 digest (#8, #12)."""
    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))
    from shared.aws_labs_core.render_claims import evaluate_claim_freshness

    labs_root = Path(args.labs_dir)
    issues: list[str] = []
    rows: list[dict[str, Any]] = []

    for d in sorted(p for p in labs_root.iterdir() if p.is_dir() and not p.name.startswith(".")):
        mf = d / "manifest.json"
        if not mf.exists():
            continue
        m = json.loads(mf.read_text(encoding="utf-8"))
        fresh = evaluate_claim_freshness(d)
        declared = str(m.get("evidence_tier", ""))
        live_flag = bool(m.get("live_verified", False))
        effective = str(fresh.get("effective_tier", ""))
        readme = (d / "README.md").read_text(encoding="utf-8") if (d / "README.md").exists() else ""

        if declared == "offline_validated" and live_flag:
            issues.append(f"{d.name}: manifest declares offline_validated but sets live_verified=true")
        if declared == "offline_validated" and re.search(r"status:\s*live[- ]verified", readme, flags=re.IGNORECASE):
            issues.append(f"{d.name}: README claims live-verified status while manifest is offline_validated")
        if declared == "live_verified" and effective == "stale":
            # Stale vs older live receipt is allowed ONLY when README transparently notes offline hardening / re-verification pending
            if not re.search(r"(hardened|stale|re-verif|2026-12-21)", readme, flags=re.IGNORECASE):
                issues.append(f"{d.name}: template digest drifted since live receipt without transparent staleness note in README")

        tpl_file = d / "infra" / "template.yaml"
        sha_short = hashlib.sha256(tpl_file.read_bytes()).hexdigest()[:12] if tpl_file.exists() else ""
        rows.append(
            {
                "slug": d.name,
                "declared_tier": declared,
                "effective_tier": effective,
                "template_sha256_short": sha_short,
                "receipt_bound": fresh.get("receipt_digest_matches", False),
            }
        )

    out = {
        "audited_at": datetime.now(timezone.utc).isoformat(),
        "lab_count": len(rows),
        "passed": len(issues) == 0,
        "issues": issues,
        "labs": rows,
    }
    print(json.dumps(out, indent=2))
    return 0 if not issues else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Zero-AWS-spend research, schema introspection, pricing, and lab audit CLI."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_wn = sub.add_parser("whats-new", help="Scan AWS What's New RSS for Data & AI launches")
    p_wn.add_argument("--topic", choices=("data-ai", "all"), default="data-ai")
    p_wn.add_argument("--limit", type=int, default=20)
    p_wn.add_argument("--offline-xml", default="", help="Optional local RSS XML fixture for offline testing")
    p_wn.set_defaults(func=cmd_whats_new)

    p_cfn = sub.add_parser("cfn-schema", help="Inspect cfn-lint CloudFormation resource schemas locally")
    p_cfn.add_argument("resource_type", nargs="?", default="", help="e.g. AWS::S3Vectors::Index")
    p_cfn.add_argument("--region", default="us-west-2")
    p_cfn.add_argument("--search", default="", help="Search resource types containing substring")
    p_cfn.add_argument("--full", action="store_true", help="Print full JSON schema")
    p_cfn.set_defaults(func=cmd_cfn_schema)

    p_pf = sub.add_parser("pricing-fetch", help="Query public AWS Bulk Price List offer index (no credentials)")
    p_pf.add_argument("--service", default="", help="Substring filter (e.g. Bedrock, S3, DSQL)")
    p_pf.add_argument("--limit", type=int, default=25)
    p_pf.set_defaults(func=cmd_pricing_fetch)

    p_la = sub.add_parser("lab-audit", help="Audit all labs for schema, manifest, frugality, and hygiene")
    p_la.add_argument("--labs-dir", default=str(LABS_DIR))
    p_la.add_argument("--strict", action="store_true")
    p_la.set_defaults(func=cmd_lab_audit)

    p_pa = sub.add_parser("pricing-audit", help="Audit price cards across all labs")
    p_pa.add_argument("--labs-dir", default=str(LABS_DIR))
    p_pa.set_defaults(func=cmd_pricing_audit)

    p_gm = sub.add_parser("generate-matrix", help="Generate digest-bound Markdown lab matrix")
    p_gm.add_argument("--labs-dir", default=str(LABS_DIR))
    p_gm.add_argument("--out", default="", help="Optional output markdown file path")
    p_gm.set_defaults(func=cmd_generate_matrix)

    p_sc = sub.add_parser("scaffold", help="Scaffold a new frugal AWS Data/AI starter lab")
    p_sc.add_argument("slug", help="Lowercase hyphenated lab slug (e.g. s3-metadata-audit)")
    p_sc.add_argument("--title", required=True)
    p_sc.add_argument("--industry", required=True)
    p_sc.add_argument("--services", default="AWS Lambda,Amazon CloudWatch Logs")
    p_sc.add_argument("--out-dir", default=str(LABS_DIR))
    p_sc.add_argument("--force", action="store_true")
    p_sc.set_defaults(func=cmd_scaffold)

    p_rd = sub.add_parser("radar-diff", help="Diff cfn-lint Data & AI schemas against existing labs")
    p_rd.add_argument("--labs-dir", default=str(LABS_DIR))
    p_rd.add_argument("--region", default="us-west-2")
    p_rd.add_argument("--markdown-out", default="", help="Optional markdown report output path")
    p_rd.set_defaults(func=cmd_radar_diff)

    p_pd = sub.add_parser("price-drift", help="Check pricing/us-west-2.json freshness and optional live Bulk Price List")
    p_pd.add_argument("--labs-dir", default=str(LABS_DIR))
    p_pd.add_argument("--live-index", action="store_true", help="Also verify public AWS Bulk Price List index ($0 creds)")
    p_pd.set_defaults(func=cmd_price_drift)

    p_ca = sub.add_parser("claim-audit", help="Verify digest-bound evidence claim honesty across all labs (#8, #12)")
    p_ca.add_argument("--labs-dir", default=str(LABS_DIR))
    p_ca.set_defaults(func=cmd_claim_audit)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
