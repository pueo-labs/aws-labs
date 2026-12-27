#!/usr/bin/env python3
"""Unified zero-AWS-spend control plane CLI & Local Python Architecture Studio."""

from __future__ import annotations

import argparse
import http.server
import importlib.util
import json
import subprocess
import sys
import urllib.parse
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
LABS_DIR = REPO_ROOT / "labs"
CATALOG_DIR = REPO_ROOT / "catalog"
PRICING_PATH = REPO_ROOT / "pricing" / "us-west-2.json"
ALLOWED_STATIC_ROOTS = ("catalog", "labs", "modules", "docs", "pricing", "policies")
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from shared.aws_labs_core.lifecycle import load_manifest, template_digest
from shared.aws_labs_core.render_claims import evaluate_claim_freshness


def _lab_dirs() -> list[Path]:
    return sorted(p for p in LABS_DIR.iterdir() if p.is_dir() and not p.name.startswith("."))


def _valid_lab_dir(slug: str) -> Path | None:
    if not slug or "/" in slug or "\\" in slug or ".." in slug:
        return None
    candidate = (LABS_DIR / slug).resolve()
    if candidate.parent != LABS_DIR.resolve():
        return None
    if candidate.is_dir() and (candidate / "manifest.json").exists():
        return candidate
    return None


def _list_labs_payload() -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    for d in _lab_dirs():
        m = load_manifest(d)
        tpl = d / "infra" / "template.yaml"
        fresh = evaluate_claim_freshness(d)
        rows.append(
            {
                "slug": m["slug"],
                "title": m.get("title", m["slug"]),
                "version": m.get("version"),
                "industry": m.get("industry") or m.get("scenario"),
                "declared_tier": m.get("evidence_tier"),
                "effective_tier": fresh["effective_tier"],
                "template_sha256_short": template_digest(tpl)[:12] if tpl.exists() else "",
                "price_date": m.get("price_snapshot_date"),
            }
        )
    return {"count": len(rows), "labs": rows}


def _run_subprocess_json(cmd: list[str]) -> tuple[int, dict[str, Any]]:
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    stdout = proc.stdout.strip()
    if stdout.startswith(("{", "[")):
        try:
            return proc.returncode, json.loads(stdout)
        except json.JSONDecodeError:
            pass
    return proc.returncode, {"exit_code": proc.returncode, "stdout": proc.stdout, "stderr": proc.stderr}


def _load_lab_artifacts(lab_dir: Path) -> dict[str, Any]:
    manifest = load_manifest(lab_dir)
    tpl_path = lab_dir / "infra" / "template.yaml"
    template_yaml = tpl_path.read_text(encoding="utf-8") if tpl_path.exists() else ""

    source_files: list[dict[str, str]] = []
    for sub in ("src", "lambda", "backend", "webapp"):
        src_dir = lab_dir / sub
        if src_dir.is_dir():
            for py in sorted(src_dir.glob("*.py")):
                source_files.append(
                    {
                        "path": py.relative_to(REPO_ROOT).as_posix(),
                        "content": py.read_text(encoding="utf-8"),
                    }
                )

    fixtures: list[dict[str, Any]] = []
    fix_dir = lab_dir / "fixtures"
    if fix_dir.is_dir():
        for fp in sorted(fix_dir.glob("*.json"))[:5]:
            fixtures.append(
                {
                    "path": fp.relative_to(REPO_ROOT).as_posix(),
                    "content": fp.read_text(encoding="utf-8"),
                }
            )

    return {
        "slug": lab_dir.name,
        "manifest": manifest,
        "template_sha256": template_digest(tpl_path) if tpl_path.exists() else "",
        "template_yaml": template_yaml,
        "sources": source_files,
        "fixtures": fixtures,
    }


def _invoke_lab_python(lab_dir: Path, payload: dict[str, Any]) -> dict[str, Any]:
    """Execute a lab's real Python lambda_handler (or offline validator fallback) locally at $0 spend."""
    src_dir = lab_dir / "src"
    if src_dir.is_dir():
        for py in sorted(src_dir.glob("*.py")):
            mod_name = f"studio_{lab_dir.name.replace('-', '_')}_{py.stem}"
            spec = importlib.util.spec_from_file_location(mod_name, py)
            if spec and spec.loader:
                mod = importlib.util.module_from_spec(spec)
                sys.modules[mod_name] = mod
                spec.loader.exec_module(mod)
                handler = getattr(mod, "lambda_handler", None)
                if callable(handler):
                    event = dict(payload)
                    event["mode"] = "offline"
                    event["force_offline"] = True
                    result = handler(event, None)
                    return {
                        "slug": lab_dir.name,
                        "execution_mode": "real_python_lambda_handler",
                        "module": py.relative_to(REPO_ROOT).as_posix(),
                        "aws_spend_usd": 0.0,
                        "result": result,
                    }

    rc, data = _run_subprocess_json(
        [sys.executable, str(lab_dir / "scripts" / "validate.py"), "--run-id", "StudioInvoke01", "--offline"]
    )
    return {
        "slug": lab_dir.name,
        "execution_mode": "real_python_offline_engine",
        "exit_code": rc,
        "aws_spend_usd": 0.0,
        "result": data,
    }


def compute_tco_comparison(
    *,
    pattern: str,
    monthly_requests: int = 100_000,
    corpus_gb: float = 5.0,
    avg_tokens_per_req: int = 800,
) -> dict[str, Any]:
    """Compute monthly frugal serverless vs always-on comparator TCO from pricing/us-west-2.json."""
    pricing = json.loads(PRICING_PATH.read_text(encoding="utf-8"))
    benchmarks = pricing.get("tco_benchmarks") or {}
    patterns = benchmarks.get("patterns") or {}
    models = pricing.get("bedrock_models") or {}
    cat = pricing.get("resource_cost_catalog") or {}

    reqs = max(1, int(monthly_requests))
    gb = max(0.1, float(corpus_gb))
    toks = max(50, int(avg_tokens_per_req))

    if pattern == "vector_rag":
        s3v = cat["AWS::S3Vectors::Index"]
        frugal = (gb * s3v["storage_gb_month_usd"]) + (reqs / 1_000_000 * s3v["query_per_million_usd"]) + ((reqs * 0.00001) * s3v["query_tb_scanned_usd"])
        comp = float(patterns["vector_rag"]["comparator_fixed_monthly_usd"]) + (gb * 0.024)
        meta = patterns["vector_rag"]
    elif pattern == "serverless_sql":
        dsql = cat["AWS::DSQL::Cluster"]
        # Assume ~5 DPU per transactional request
        frugal = ((reqs * 5) / 1_000_000 * dsql["list_price_usd"]) + (gb * dsql["storage_gb_month_usd"])
        comp = float(patterns["serverless_sql"]["comparator_fixed_monthly_usd"]) + (gb * 0.10)
        meta = patterns["serverless_sql"]
    elif pattern == "prompt_routing":
        lite = models["amazon.nova-lite-v1:0"]
        pro = models["amazon.nova-pro-v1:0"]
        in_m = (reqs * toks * 0.7) / 1_000_000
        out_m = (reqs * toks * 0.3) / 1_000_000
        cost_lite = in_m * lite["input_per_1m_usd"] + out_m * lite["output_per_1m_usd"]
        cost_pro = in_m * pro["input_per_1m_usd"] + out_m * pro["output_per_1m_usd"]
        ratio = float(patterns["prompt_routing"]["routed_lite_ratio"])
        frugal = ratio * cost_lite + (1.0 - ratio) * cost_pro
        comp = cost_pro
        meta = patterns["prompt_routing"]
    elif pattern == "iceberg_lakehouse":
        s3t = cat["AWS::S3Tables::Table"]
        athena = cat["AWS::Athena::WorkGroup"]
        # Pruned query scans 14 MB (0.0000133 TB) per query; assume 1% of requests are analytic queries
        queries = max(10, int(reqs * 0.01))
        tb_scanned = queries * (14.0 / (1024 * 1024))
        frugal = (gb * s3t["list_price_usd"]) + (tb_scanned * athena["list_price_usd"])
        comp = float(patterns["iceberg_lakehouse"]["comparator_fixed_monthly_usd"]) + (gb * 0.023)
        meta = patterns["iceberg_lakehouse"]
    else:
        return {"error": f"Unknown TCO pattern '{pattern}'", "supported_patterns": sorted(patterns.keys())}

    savings_usd = max(0.0, comp - frugal)
    savings_pct = round((savings_usd / comp) * 100.0, 1) if comp > 0 else 0.0
    return {
        "pattern": pattern,
        "title": meta["title"],
        "pricing_snapshot_date": pricing.get("snapshot_date"),
        "free_tier_assumed": False,
        "inputs": {
            "monthly_requests": reqs,
            "corpus_gb": gb,
            "avg_tokens_per_req": toks,
        },
        "frugal_service": meta["frugal_service"],
        "frugal_monthly_usd": round(frugal, 4),
        "comparator_service": meta["comparator_service"],
        "comparator_monthly_usd": round(comp, 4),
        "estimated_monthly_savings_usd": round(savings_usd, 4),
        "estimated_savings_pct": savings_pct,
    }


class StudioRequestHandler(http.server.SimpleHTTPRequestHandler):
    """Serves safe static catalog assets plus live local Python Studio JSON APIs ($0 AWS spend)."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, directory=str(REPO_ROOT), **kwargs)

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return

    def _send_json(self, status: int, body: dict[str, Any]) -> None:
        encoded = json.dumps(body, indent=2).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(encoded)

    def _read_json_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or "0")
        if length <= 0:
            return {}
        raw = self.rfile.read(min(length, 65536)).decode("utf-8", errors="replace")
        if not raw.strip():
            return {}
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}

    def _is_safe_static_path(self, url_path: str) -> bool:
        clean = urllib.parse.unquote(url_path).lstrip("/")
        if not clean:
            return False
        parts = [p for p in clean.split("/") if p]
        if any(p.startswith(".") or p == ".." or p == "__pycache__" for p in parts):
            return False
        return parts[0] in ALLOWED_STATIC_ROOTS

    def do_GET(self) -> None:  # noqa: N802
        path = urllib.parse.urlparse(self.path).path
        if path == "/api/health":
            self._send_json(
                200,
                {
                    "status": "ok",
                    "mode": "live_local_python",
                    "aws_spend_usd": 0.0,
                    "lab_count": len(_lab_dirs()),
                },
            )
            return
        if path == "/api/labs":
            self._send_json(200, _list_labs_payload())
            return
        if path == "/api/tco/benchmarks":
            pricing = json.loads(PRICING_PATH.read_text(encoding="utf-8"))
            self._send_json(200, pricing.get("tco_benchmarks") or {})
            return
        if path == "/api/budgets":
            from tools.budget_planner import build_all_budgets

            self._send_json(200, build_all_budgets())
            return
        if path.startswith("/api/lab/"):
            parts = path.strip("/").split("/")
            if len(parts) == 4 and parts[0] == "api" and parts[1] == "lab":
                slug, action = parts[2], parts[3]
                lab_dir = _valid_lab_dir(slug)
                if not lab_dir:
                    self._send_json(404, {"error": f"Unknown lab '{slug}'"})
                    return
                if action == "artifacts":
                    self._send_json(200, _load_lab_artifacts(lab_dir))
                    return
                if action == "plan":
                    rc, data = _run_subprocess_json(
                        [sys.executable, str(lab_dir / "scripts" / "plan.py"), "--run-id", "StudioPlan01"]
                    )
                    self._send_json(200 if rc == 0 else 500, data)
                    return
                if action == "graph":
                    from tools.cfn_graph import build_cfn_graph

                    self._send_json(200, build_cfn_graph(lab_dir / "infra" / "template.yaml"))
                    return
                if action == "budget":
                    from tools.budget_planner import estimate_lab_budgets

                    self._send_json(200, estimate_lab_budgets(lab_dir))
                    return
            self._send_json(404, {"error": f"Unknown API endpoint '{path}'"})
            return
        if not self._is_safe_static_path(path):
            self._send_json(403, {"error": f"Static access forbidden for '{path}'"})
            return
        super().do_GET()

    def do_POST(self) -> None:  # noqa: N802
        path = urllib.parse.urlparse(self.path).path
        if path == "/api/tco":
            try:
                body = self._read_json_body()
            except json.JSONDecodeError as exc:
                self._send_json(400, {"error": f"Invalid JSON body: {exc}"})
                return
            res = compute_tco_comparison(
                pattern=str(body.get("pattern") or "vector_rag"),
                monthly_requests=int(body.get("monthly_requests") or 100_000),
                corpus_gb=float(body.get("corpus_gb") or 5.0),
                avg_tokens_per_req=int(body.get("avg_tokens_per_req") or 800),
            )
            self._send_json(200 if "error" not in res else 400, res)
            return
        if path == "/api/redteam":
            try:
                body = self._read_json_body()
            except json.JSONDecodeError as exc:
                self._send_json(400, {"error": f"Invalid JSON body: {exc}"})
                return
            from tools.redteam_suite import run_redteam_suite

            lab_filter = body.get("lab")
            if lab_filter is not None and str(lab_filter) != "platform" and _valid_lab_dir(str(lab_filter)) is None:
                self._send_json(404, {"error": f"Unknown lab '{lab_filter}'"})
                return
            report = run_redteam_suite(lab_filter=str(lab_filter) if lab_filter else None)
            self._send_json(200 if report["all_defended"] else 500, report)
            return
        if path == "/api/advisor":
            try:
                body = self._read_json_body()
            except json.JSONDecodeError as exc:
                self._send_json(400, {"error": f"Invalid JSON body: {exc}"})
                return
            from tools.architecture_advisor import advise_architecture

            rec = advise_architecture(
                use_case=str(body.get("use_case") or "regulated_copilot"),
                monthly_requests=int(body.get("monthly_requests") or 100_000),
                corpus_gb=float(body.get("corpus_gb") or 10.0),
                compliance_strict=bool(body.get("compliance_strict", True)),
                hitl_hours=float(body.get("hitl_hours") or 0.0),
            )
            self._send_json(200, rec)
            return

        parts = path.strip("/").split("/")
        if len(parts) == 4 and parts[0] == "api" and parts[1] == "lab":
            slug, action = parts[2], parts[3]
            lab_dir = _valid_lab_dir(slug)
            if not lab_dir:
                self._send_json(404, {"error": f"Unknown lab '{slug}'"})
                return
            try:
                body = self._read_json_body()
            except json.JSONDecodeError as exc:
                self._send_json(400, {"error": f"Invalid JSON body: {exc}"})
                return

            if action == "validate":
                run_id = str(body.get("run_id") or "StudioVal01")
                rc, data = _run_subprocess_json(
                    [sys.executable, str(lab_dir / "scripts" / "validate.py"), "--run-id", run_id, "--offline"]
                )
                self._send_json(200 if rc == 0 else 500, data)
                return
            if action == "audit":
                rc, data = _run_subprocess_json(
                    [sys.executable, str(REPO_ROOT / "tools" / "policy_gate.py"), "--lab", slug, "--json"]
                )
                self._send_json(200 if rc == 0 else 422, data)
                return
            if action == "invoke":
                try:
                    res = _invoke_lab_python(lab_dir, body)
                    self._send_json(200, res)
                except Exception as exc:  # noqa: BLE001
                    self._send_json(500, {"error": str(exc)})
                return
        self._send_json(404, {"error": f"Unknown POST API endpoint '{path}'"})


def create_studio_server(host: str = "127.0.0.1", port: int = 8787) -> http.server.ThreadingHTTPServer:
    return http.server.ThreadingHTTPServer((host, port), StudioRequestHandler)


def cmd_list(_args: argparse.Namespace) -> int:
    print(json.dumps(_list_labs_payload(), indent=2))
    return 0


def cmd_validate_all(args: argparse.Namespace) -> int:
    results = []
    all_ok = True
    for d in _lab_dirs():
        script = d / "scripts" / "validate.py"
        proc = subprocess.run(
            [sys.executable, str(script), "--run-id", args.run_id, "--offline"],
            capture_output=True,
            text=True,
            check=False,
        )
        ok = proc.returncode == 0
        summary = {}
        if ok and proc.stdout.strip().startswith("{"):
            summary = json.loads(proc.stdout).get("summary", {})
        if not ok or not summary.get("passed", False):
            all_ok = False
        results.append(
            {
                "slug": d.name,
                "passed": ok and bool(summary.get("passed", False)),
                "check_count": summary.get("check_count", 0),
                "error": "" if ok else (proc.stderr or proc.stdout).strip()[:200],
            }
        )
    print(json.dumps({"run_id": args.run_id, "mode": "offline", "all_passed": all_ok, "labs": results}, indent=2))
    return 0 if all_ok else 1


def cmd_serve_catalog(args: argparse.Namespace) -> int:
    server = create_studio_server(args.host, args.port)
    actual_port = server.server_address[1]
    url = f"http://{args.host}:{actual_port}/catalog/workbench.html"
    print(f"Serving aws-labs Live Local Python Architecture Studio at {url} (Ctrl-C to stop; $0 AWS spend)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


def cmd_run_lab(args: argparse.Namespace) -> int:
    """Universal 1-touch bounded runner for any lab (supports $0 --offline qualification)."""
    lab_dir = _valid_lab_dir(args.lab)
    if not lab_dir:
        print(json.dumps({"error": f"Unknown lab '{args.lab}'"}))
        return 2
    if not args.offline:
        dedicated = lab_dir / "scripts" / "run.py"
        if dedicated.exists():
            cmd = [sys.executable, str(dedicated), "--run-id", args.run_id, "--region", args.region]
            if args.sandbox_confirm:
                cmd.extend(["--sandbox-confirm", args.sandbox_confirm])
            if args.allowed_account_id:
                cmd.extend(["--allowed-account-id", args.allowed_account_id])
            return subprocess.run(cmd, check=False).returncode
        print("ERROR: Live 1-touch run requires --offline (zero spend) or a lab with scripts/run.py + --sandbox-confirm yes-sandbox.", file=sys.stderr)
        return 2

    rc_plan, plan_data = _run_subprocess_json([sys.executable, str(lab_dir / "scripts" / "plan.py"), "--run-id", args.run_id])
    rc_val, val_data = _run_subprocess_json([sys.executable, str(lab_dir / "scripts" / "validate.py"), "--run-id", args.run_id, "--offline"])
    rc_gate, gate_data = _run_subprocess_json([sys.executable, str(REPO_ROOT / "tools" / "policy_gate.py"), "--lab", args.lab, "--json"])
    passed = rc_plan == 0 and rc_val == 0 and rc_gate == 0 and bool(val_data.get("summary", {}).get("passed")) and bool(gate_data.get("passed"))
    tpl = lab_dir / "infra" / "template.yaml"
    receipt = {
        "lab": args.lab,
        "run_id": args.run_id,
        "mode": "offline",
        "aws_spend_usd": 0.0,
        "template_digest_sha256": template_digest(tpl) if tpl.exists() else "",
        "cost_allocation_tags": {"Project": "aws-labs", "Environment": "sandbox", "lab": args.lab, "run-id": args.run_id},
        "plan_ok": rc_plan == 0,
        "validate_summary": val_data.get("summary", {}),
        "policy_gate_passed": gate_data.get("passed", False),
        "policy_gate_rules": gate_data.get("rules_enforced", 14),
        "summary": {"passed": passed, "clean": True},
    }
    print(json.dumps(receipt, indent=2))
    return 0 if passed else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Unified control-plane CLI & Local Architecture Studio for aws-labs")
    sub = parser.add_subparsers(dest="command", required=True)

    p_list = sub.add_parser("list", help="List all labs with versions, tiers, and template digests")
    p_list.set_defaults(func=cmd_list)

    p_val = sub.add_parser("validate-all", help="Run --offline validation across every lab")
    p_val.add_argument("--run-id", default="AllOffline01")
    p_val.set_defaults(func=cmd_validate_all)

    p_srv = sub.add_parser("serve-catalog", help="Serve the live Local Python Architecture Studio locally")
    p_srv.add_argument("--host", default="127.0.0.1")
    p_srv.add_argument("--port", type=int, default=8787)
    p_srv.set_defaults(func=cmd_serve_catalog)

    p_run = sub.add_parser("run", help="Universal 1-touch bounded lab runner (--offline for $0 spend)")
    p_run.add_argument("--lab", required=True)
    p_run.add_argument("--run-id", default="OneTouch01")
    p_run.add_argument("--region", default="us-west-2")
    p_run.add_argument("--offline", action="store_true")
    p_run.add_argument("--sandbox-confirm", default="")
    p_run.add_argument("--allowed-account-id", default="")
    p_run.set_defaults(func=cmd_run_lab)

    args = parser.parse_args()
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
