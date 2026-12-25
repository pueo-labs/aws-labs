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
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from shared.aws_labs_core.lifecycle import load_manifest, template_digest
from shared.aws_labs_core.render_claims import evaluate_claim_freshness


def _lab_dirs() -> list[Path]:
    return sorted(p for p in LABS_DIR.iterdir() if p.is_dir() and not p.name.startswith("."))


def _valid_lab_dir(slug: str) -> Path | None:
    if not slug or "/" in slug or "\\" in slug or ".." in slug:
        return None
    candidate = LABS_DIR / slug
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
    for sub in ("src", "lambda"):
        src_dir = lab_dir / sub
        if src_dir.is_dir():
            for py in sorted(src_dir.glob("*.py")):
                source_files.append(
                    {
                        "path": str(py.relative_to(REPO_ROOT)),
                        "content": py.read_text(encoding="utf-8"),
                    }
                )

    fixtures: list[dict[str, Any]] = []
    fix_dir = lab_dir / "fixtures"
    if fix_dir.is_dir():
        for fp in sorted(fix_dir.glob("*.json"))[:5]:
            fixtures.append(
                {
                    "path": str(fp.relative_to(REPO_ROOT)),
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
            spec = importlib.util.spec_from_file_location(f"studio_{lab_dir.name.replace('-', '_')}_{py.stem}", py)
            if spec and spec.loader:
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                handler = getattr(mod, "lambda_handler", None)
                if callable(handler):
                    event = dict(payload)
                    event.setdefault("mode", "offline")
                    result = handler(event, None)
                    return {
                        "slug": lab_dir.name,
                        "execution_mode": "real_python_lambda_handler",
                        "module": str(py.relative_to(REPO_ROOT)),
                        "aws_spend_usd": 0.0,
                        "result": result,
                    }

    # Labs without a standalone lambda_handler (e.g. pure CloudFormation / Athena / Clean Rooms / AgentCore web)
    # run their real offline validation harness instead.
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


class StudioRequestHandler(http.server.SimpleHTTPRequestHandler):
    """Serves static catalog assets plus live local Python Studio JSON APIs ($0 AWS spend)."""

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
            self._send_json(404, {"error": f"Unknown API endpoint '{path}'"})
            return
        super().do_GET()

    def do_POST(self) -> None:  # noqa: N802
        path = urllib.parse.urlparse(self.path).path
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

    args = parser.parse_args()
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
