"""Offline tests for Issue #34 post-quantum transport, credential, and managed-service trust inventory."""

from __future__ import annotations

import copy
import json
import socket
import subprocess
import sys
import urllib.request
from pathlib import Path
from unittest.mock import Mock

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools import pq_inventory as pq

FIXTURES_DIR = REPO_ROOT / "tests" / "fixtures" / "pq_receipts"


def test_pq_inventory_audit_passes_all_23_labs_with_zero_findings() -> None:
    report = pq.audit_inventory()
    assert report["passed"] is True, json.dumps(report["findings"], indent=2)
    assert report["finding_count"] == 0
    assert report["labs_total"] == 23
    assert report["labs_inventoried"] == 23
    assert report["total_hops"] == 27
    assert sum(report["tls13_minimum_postures"].values()) == 27
    assert report["tls13_minimum_postures"].get("enforced_tls13_only", 0) == 0
    assert report["tls13_minimum_postures"].get("not_applicable_loopback") == 1
    assert report["live_pilot_executed"] is False


def test_pq_inventory_validates_cnsa2_and_nist_ir_8547_milestones(tmp_path: Path) -> None:
    inv = pq.load_inventory()
    milestones = inv["standards_milestones"]
    assert milestones["cnsa_2_0"]["acquisition_gate"] == "2027-01-01"
    assert milestones["cnsa_2_0"]["legacy_retirement"] == "2030-12-31"
    assert milestones["cnsa_2_0"]["operational_mandate"] == "2031-12-31"
    assert milestones["cnsa_2_0"]["tls_minimum_version"] == "TLSv1.3"
    assert milestones["nist_ir_8547"]["published_month"] == "2026-10"
    assert milestones["nist_ir_8547"]["classical_pkc_deprecated_after"] == "2030-12-31"
    assert milestones["nist_ir_8547"]["classical_pkc_disallowed_after"] == "2035-12-31"
    assert milestones["tls_kex_profile_tiers"]["commercial_rfc10024"]["codepoints"]["X25519MLKEM768"] == "0x11EC"
    assert milestones["tls_kex_profile_tiers"]["cnsa2_hybrid"]["codepoints"]["SecP384r1MLKEM1024"] == "0x11ED"

    mutated = copy.deepcopy(inv)
    mutated["standards_milestones"]["cnsa_2_0"]["acquisition_gate"] = "2028-01-01"
    mutated["standards_milestones"]["nist_ir_8547"]["classical_pkc_disallowed_after"] = "2040-12-31"
    mutated["standards_milestones"]["tls_kex_profile_tiers"]["commercial_rfc10024"]["codepoints"]["X25519MLKEM768"] = "0x0000"
    bad_path = tmp_path / "bad_milestones.json"
    bad_path.write_text(json.dumps(mutated), encoding="utf-8")

    report = pq.audit_inventory(inventory_path=bad_path)
    assert report["passed"] is False
    assert any("acquisition_gate" in finding for finding in report["findings"])
    assert any("classical_pkc_disallowed_after" in finding for finding in report["findings"])
    assert any("0x11EC" in finding for finding in report["findings"])


def test_pq_inventory_blocks_false_tls13_pinning_and_loopback_abuse(tmp_path: Path) -> None:
    inv = pq.load_inventory()
    mutated = copy.deepcopy(inv)
    # Claiming TLS 1.3-only pinning on a lab whose template only enforces aws:SecureTransport must fail
    mutated["hops"][3]["tls_1_3_minimum"]["posture"] = "enforced_tls13_only"
    mutated["hops"][3]["tls_1_3_minimum"]["template_pins_tls13"] = True
    # Marking an AWS network hop as loopback must also fail
    mutated["hops"][4]["tls_1_3_minimum"]["posture"] = "not_applicable_loopback"
    bad_path = tmp_path / "bad_tls13.json"
    bad_path.write_text(json.dumps(mutated), encoding="utf-8")

    report = pq.audit_inventory(inventory_path=bad_path)
    assert report["passed"] is False
    assert any("infra/template.yaml does not pin TLS 1.3" in finding for finding in report["findings"])
    assert any("non-local network hop cannot use" in finding for finding in report["findings"])


def test_pq_inventory_blocks_false_assurance_on_non_live_hops(tmp_path: Path) -> None:
    inv = pq.load_inventory()
    mutated = copy.deepcopy(inv)
    # Claiming a negotiated PQ group without observed_live evidence must fail audit
    mutated["hops"][3]["tls_kex_rfc10024"]["negotiated_group"] = "X25519MLKEM768"
    bad_path = tmp_path / "bad_inventory.json"
    bad_path.write_text(json.dumps(mutated), encoding="utf-8")

    report = pq.audit_inventory(inventory_path=bad_path)
    assert report["passed"] is False
    assert any("false assurance blocked" in finding for finding in report["findings"])


def test_pq_inventory_detects_missing_lab_and_unauthorized_pilot_execution(tmp_path: Path) -> None:
    inv = pq.load_inventory()
    mutated = copy.deepcopy(inv)
    mutated["live_pilot_policy"]["executed"] = True
    mutated["hops"] = [h for h in mutated["hops"] if h["scope_id"] != "s3-vectors-rag"]
    bad_path = tmp_path / "missing_lab.json"
    bad_path.write_text(json.dumps(mutated), encoding="utf-8")

    report = pq.audit_inventory(inventory_path=bad_path)
    assert report["passed"] is False
    assert any("s3-vectors-rag" in finding for finding in report["findings"])
    assert any("live_pilot_policy.executed" in finding for finding in report["findings"])


@pytest.mark.parametrize(
    (
        "fixture_name",
        "expected_outcome",
        "expected_tls13_ok",
        "expected_kex_tier",
        "expected_pq_kex",
        "expected_policy_ok",
        "expected_e2e_pq",
    ),
    [
        ("known_hybrid_kex_classical_auth.json", "known_compliant", True, "commercial_rfc10024", True, True, False),
        ("known_cnsa2_hybrid_kex_classical_auth.json", "known_compliant", True, "cnsa2_hybrid", True, True, False),
        ("unsupported_classical_only.json", "unsupported", True, "classical", False, False, False),
        ("downgraded_from_hybrid.json", "downgraded", True, "classical", False, False, False),
        ("downgraded_tls12_legacy.json", "downgraded", False, "classical", False, False, False),
        ("unknown_static_https_only.json", "unknown", False, "unknown", False, False, False),
    ],
)
def test_offline_receipt_fixtures_cover_known_unsupported_downgraded_and_unknown(
    fixture_name: str,
    expected_outcome: str,
    expected_tls13_ok: bool,
    expected_kex_tier: str,
    expected_pq_kex: bool,
    expected_policy_ok: bool,
    expected_e2e_pq: bool,
) -> None:
    receipt = json.loads((FIXTURES_DIR / fixture_name).read_text(encoding="utf-8"))
    result = pq.evaluate_pq_receipt(receipt)

    assert result["tls_kex"]["outcome"] == expected_outcome
    assert result["tls_kex"]["tls13_minimum_met"] is expected_tls13_ok
    assert result["tls_kex"]["kex_profile_tier"] == expected_kex_tier
    assert result["tls_kex"]["pq_kex_established"] is expected_pq_kex
    assert result["tls_kex"]["policy_satisfied"] is expected_policy_ok
    assert result["peer_auth"]["cryptographic_posture"] == "classical"
    assert result["peer_auth"]["pq_auth_established"] is False
    assert result["storage_at_rest"]["proves_pq_transport"] is False
    assert result["end_to_end_pq_established"] is expected_e2e_pq
    assert result["warnings"], f"Expected explicit guardrail warning for {fixture_name}"


def test_evaluate_receipt_enforces_tls13_minimum_floor() -> None:
    # 1. TLS 1.2 on preferred policy with no prior PQ support classifies as unsupported (never known_compliant)
    tls12_unsupported = {
        "receipt_id": "tls12-unsupported-01",
        "hop_id": "module:frugal-serverless-web-bff:browser-to-http-api",
        "evidence_tier": "observed_live",
        "policy_tls_kex_capability": "preferred",
        "tls_observation": {
            "tls_version": "TLSv1.2",
            "negotiated_group": "secp256r1",
            "server_pq_supported": False,
            "server_previously_observed_pq": False,
            "downgrade_detected": False,
        },
        "peer_auth": {
            "mechanism": "AWS-managed X.509 cert",
            "cryptographic_posture": "classical",
        },
    }
    res_unsup = pq.evaluate_pq_receipt(tls12_unsupported)
    assert res_unsup["tls_kex"]["outcome"] == "unsupported"
    assert res_unsup["tls_kex"]["tls13_minimum_met"] is False
    assert res_unsup["tls_kex"]["kex_profile_tier"] == "classical"
    assert res_unsup["tls_kex"]["pq_kex_established"] is False
    assert res_unsup["tls_kex"]["policy_satisfied"] is False
    assert any("TLS 1.3 minimum violated" in w for w in res_unsup["warnings"])

    # 2. TLS 1.2 falsely paired with a hybrid group must still fail TLS 1.3 minimum
    tls12_bogus_hybrid = copy.deepcopy(tls12_unsupported)
    tls12_bogus_hybrid["policy_tls_kex_capability"] = "required"
    tls12_bogus_hybrid["tls_observation"]["negotiated_group"] = "X25519MLKEM768"
    res_bogus = pq.evaluate_pq_receipt(tls12_bogus_hybrid)
    assert res_bogus["tls_kex"]["outcome"] == "downgraded"
    assert res_bogus["tls_kex"]["tls13_minimum_met"] is False
    assert res_bogus["tls_kex"]["pq_kex_established"] is False
    assert res_bogus["tls_kex"]["policy_satisfied"] is False
    assert any("requires TLSv1.3" in w for w in res_bogus["warnings"])

    # 3. Missing tls_version must never classify as known_compliant even if hybrid group is reported
    missing_tls_version = {
        "receipt_id": "missing-tls-version-01",
        "hop_id": "agentcore:operator-to-agentcore-gateway",
        "evidence_tier": "observed_live",
        "policy_tls_kex_capability": "preferred",
        "tls_observation": {
            "tls_version": None,
            "negotiated_group": "X25519MLKEM768",
        },
        "peer_auth": {
            "mechanism": "AWS IAM SigV4",
            "cryptographic_posture": "classical",
        },
    }
    res_missing = pq.evaluate_pq_receipt(missing_tls_version)
    assert res_missing["tls_kex"]["outcome"] == "unknown"
    assert res_missing["tls_kex"]["tls_version"] == "unknown"
    assert res_missing["tls_kex"]["tls13_minimum_met"] is False
    assert res_missing["tls_kex"]["kex_profile_tier"] == "unknown"
    assert res_missing["tls_kex"]["pq_kex_established"] is False
    assert res_missing["tls_kex"]["policy_satisfied"] is False
    assert any("missing tls_version" in w for w in res_missing["warnings"])


def test_evaluate_receipt_distinguishes_cnsa2_hybrid_from_commercial_rfc10024() -> None:
    cnsa_receipt = json.loads(
        (FIXTURES_DIR / "known_cnsa2_hybrid_kex_classical_auth.json").read_text(encoding="utf-8")
    )
    cnsa_res = pq.evaluate_pq_receipt(cnsa_receipt)
    assert cnsa_res["tls_kex"]["outcome"] == "known_compliant"
    assert cnsa_res["tls_kex"]["tls13_minimum_met"] is True
    assert cnsa_res["tls_kex"]["kex_profile_tier"] == "cnsa2_hybrid"
    assert cnsa_res["peer_auth"]["pq_auth_established"] is False
    assert cnsa_res["end_to_end_pq_established"] is False
    assert any("FIPS 140-3" in w for w in cnsa_res["warnings"])
    assert any("remains classical" in w for w in cnsa_res["warnings"])

    commercial_receipt = json.loads(
        (FIXTURES_DIR / "known_hybrid_kex_classical_auth.json").read_text(encoding="utf-8")
    )
    comm_res = pq.evaluate_pq_receipt(commercial_receipt)
    assert comm_res["tls_kex"]["kex_profile_tier"] == "commercial_rfc10024"
    assert comm_res["tls_kex"]["tls13_minimum_met"] is True
    assert comm_res["end_to_end_pq_established"] is False


def test_static_https_sse_or_green_ci_never_establishes_pq() -> None:
    synthetic_static_claim = {
        "receipt_id": "false-assurance-test",
        "hop_id": "s3-tables-lakehouse:athena-to-s3tables-and-s3",
        "evidence_tier": "offline_validated",
        "policy_tls_kex_capability": "required",
        "static_controls": {
            "https_only": True,
            "sse_enabled": True,
            "offline_ci_green": True,
        },
        "tls_observation": {
            "tls_version": "TLSv1.3",
            "negotiated_group": "X25519MLKEM768",
        },
        "peer_auth": {
            "mechanism": "AWS IAM SigV4",
            "cryptographic_posture": "classical",
        },
    }
    res = pq.evaluate_pq_receipt(synthetic_static_claim)
    assert res["tls_kex"]["outcome"] == "unknown"
    assert res["tls_kex"]["negotiated_group"] == "unknown"
    assert res["tls_kex"]["pq_kex_established"] is False
    assert res["tls_kex"]["policy_satisfied"] is False
    assert any("Static HTTPS, SSE, or green offline CI" in w for w in res["warnings"])


def test_markdown_doc_matches_inventory_and_obeys_hygiene() -> None:
    inv = pq.load_inventory()
    rendered = pq.render_markdown(inv)
    doc_path = REPO_ROOT / "docs" / "PQ_TRUST_INVENTORY.md"
    assert doc_path.is_file(), "Missing docs/PQ_TRUST_INVENTORY.md"
    committed = doc_path.read_text(encoding="utf-8")

    assert committed == rendered, "docs/PQ_TRUST_INVENTORY.md drifted from policies/pq_trust_inventory.json"
    assert "\u2014" not in committed and "\u2013" not in committed
    assert "NOT RUN" in committed
    assert "RFC 10024" in committed
    assert "NIST IR 8547" in committed
    assert "CNSA 2.0" in committed
    assert "2027-01-01" in committed
    assert "2030-12-31" in committed
    assert "2031-12-31" in committed
    assert "2035-12-31" in committed
    assert "0x11EC" in committed
    assert "SecP384r1MLKEM1024" in committed
    assert "ML-DSA-87" in committed
    assert "tls12_floor_aws_managed" in committed
    assert "not_applicable_loopback" in committed
    assert "downgraded_tls12_legacy.json" in committed
    assert "known_cnsa2_hybrid_kex_classical_auth.json" in committed

    actual_labs = sorted(p.name for p in (REPO_ROOT / "labs").iterdir() if p.is_dir() and not p.name.startswith("."))
    for slug in actual_labs:
        assert f"`{slug}`" in committed, f"Lab '{slug}' missing from docs/PQ_TRUST_INVENTORY.md"


def test_pq_inventory_cli_runs_offline_with_network_blocked(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(socket, "create_connection", Mock(side_effect=AssertionError("Network blocked")))
    monkeypatch.setattr(urllib.request, "urlopen", Mock(side_effect=AssertionError("Network blocked")))

    audit_proc = subprocess.run(
        [sys.executable, "-I", str(REPO_ROOT / "tools" / "pq_inventory.py"), "audit", "--strict"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    audit_json = json.loads(audit_proc.stdout)
    assert audit_json["passed"] is True
    assert audit_json["labs_inventoried"] == 23

    eval_proc = subprocess.run(
        [
            sys.executable,
            "-I",
            str(REPO_ROOT / "tools" / "pq_inventory.py"),
            "evaluate-receipt",
            str(FIXTURES_DIR / "downgraded_from_hybrid.json"),
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    eval_json = json.loads(eval_proc.stdout)
    assert eval_json["tls_kex"]["outcome"] == "downgraded"
    assert eval_json["tls_kex"]["policy_satisfied"] is False

    tls12_proc = subprocess.run(
        [
            sys.executable,
            "-I",
            str(REPO_ROOT / "tools" / "pq_inventory.py"),
            "evaluate-receipt",
            "--require-compliant",
            str(FIXTURES_DIR / "downgraded_tls12_legacy.json"),
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert tls12_proc.returncode == 1
    tls12_json = json.loads(tls12_proc.stdout)
    assert tls12_json["tls_kex"]["outcome"] == "downgraded"
    assert tls12_json["tls_kex"]["tls13_minimum_met"] is False

    cnsa_proc = subprocess.run(
        [
            sys.executable,
            "-I",
            str(REPO_ROOT / "tools" / "pq_inventory.py"),
            "evaluate-receipt",
            "--require-compliant",
            str(FIXTURES_DIR / "known_cnsa2_hybrid_kex_classical_auth.json"),
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    cnsa_json = json.loads(cnsa_proc.stdout)
    assert cnsa_json["tls_kex"]["outcome"] == "known_compliant"
    assert cnsa_json["tls_kex"]["kex_profile_tier"] == "cnsa2_hybrid"
    assert cnsa_json["end_to_end_pq_established"] is False
