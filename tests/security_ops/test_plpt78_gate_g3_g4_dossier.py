"""DEL 03 and SEC 05 dossier checks for PLPT-78 Gate G3/G4."""

from datetime import datetime
import json
from pathlib import Path
from typing import Any

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DOSSIER_JSON = PROJECT_ROOT / "artifacts" / "gate_g3" / "gate_g3_g4_evidence_dossier.json"
DOSSIER_REPORT = (
    PROJECT_ROOT
    / "docs"
    / "governance"
    / "pilot_evidence_and_gate_g3_g4_dossier.md"
)


def _require_nonempty_file(path: Path) -> str:
    assert path.is_file(), f"Missing required evidence: {path}"
    content = path.read_text(encoding="utf-8")
    assert content.strip(), f"Required evidence is empty: {path}"
    return content


def _load_dossier() -> dict[str, Any]:
    dossier = json.loads(_require_nonempty_file(DOSSIER_JSON))
    assert isinstance(dossier, dict) and dossier, "Dossier must be a non-empty JSON object"
    return dossier


def test_plpt78_del03_dossier_has_identity_version_and_work_item_reference():
    """DEL 03: dossier metadata identifies its version, date, and PLPT-78."""
    dossier = _load_dossier()

    assert dossier.get("dossier_id") == "DOSSIER-GATE-G3-G4-DEL03-20261130"
    assert dossier.get("dossier_version")
    generated_at = dossier.get("generated_at_utc")
    assert isinstance(generated_at, str) and generated_at
    datetime.fromisoformat(generated_at.replace("Z", "+00:00"))
    assert "DEL 03" in dossier.get("deliverable_ref", "")
    assert "PLPT-78" in dossier.get("jira_stories", [])


def test_plpt78_del03_report_records_approval_roles_and_dates():
    """DEL 03: the sign-off report records approver roles and approval dates."""
    report = _require_nonempty_file(DOSSIER_REPORT)

    for role in (
        "Lead Developer / Delivery Lead",
        "Product Owner",
        "Independent Model Reviewer",
        "Compliance & Legal Administrator",
    ):
        assert role in report
    assert "30/11/2026" in report


def test_plpt78_g3_del03_control_fixtures_pass_40_of_40():
    """DEL 03: embedded control-fixture evidence proves all 40 controls passed."""
    controls = _load_dossier()["technical_and_control_evidence"]["control_fixtures"]

    assert controls["total_fixtures"] == 40
    assert controls["passed_count"] == 40
    assert controls["failed_count"] == 0
    assert controls["status"] == "PASS"


def test_plpt78_g3_del03_supervised_pilot_meets_20_business_days():
    """DEL 03: supervised pilot telemetry meets the 20-business-day minimum."""
    pilot = _load_dossier()["supervised_pilot_telemetry_20bd"]

    assert pilot["pilot_duration_business_days"] >= pilot["min_business_days_required"] == 20
    assert pilot["min_20bd_met"] is True
    assert pilot["status"] == "PASS"


def test_plpt78_g3_del03_effort_reduction_preserves_contract_sla():
    """DEL 03: effort reduction reaches 20% without degrading on-time SLA."""
    pilot = _load_dossier()["supervised_pilot_telemetry_20bd"]

    assert pilot["triage_effort_reduction_pct"] >= 20.0
    assert pilot["effort_target_20pct_met"] is True
    assert pilot["due_date_non_inferior"] is True
    assert pilot["measured_on_time_sla_rate_pct"] >= pilot["baseline_on_time_sla_rate_pct"]


def test_plpt78_g3_del03_workspace_latency_meets_p95_target():
    """DEL 03: measured Workspace p95 latency meets the documented 3.0-second SLA."""
    latency = _load_dossier()["technical_and_control_evidence"][
        "workspace_latency_sla_ops03"
    ]

    assert latency["measured_p95_seconds"] <= latency["sla_target_p95_seconds"] == 3.0
    assert latency["status"] == "PASS"


def test_plpt78_g3_g4_resolution_keeps_commercial_expansion_deferred():
    """DEL 03: G3 technical acceptance is separate from pending G4 commercial review."""
    resolution = _load_dossier()["dual_gate_g3_g4_resolution"]
    g3 = resolution["gate_g3_technical_acceptance"]
    g4 = resolution["gate_g4_handover_and_commercial_closure"]

    assert g3["recommendation"] == "APPROVED_TECHNICAL_ACCEPTANCE"
    assert g3["active_serving_mode"] == "RULES_BASELINE"
    assert g3["non_causal_clause_acknowledged"] is True
    assert g4["status"] == "PREREQUISITES_ESTABLISHED_PENDING_COMMERCIAL_REVIEW"
    assert g4["commercial_expansion_decision"] == "DEFERRED_TO_REAL_DATA_EVALUATION"


def test_plpt78_sec05_region_evidence_has_segment_metrics_and_safe_action():
    """SEC 05: reviewed region segments include coverage, maturity, and a fallback action."""
    review = _load_dossier()["exclusionary_proxy_and_segment_review_sec05"]
    assert "SEC 05" in review["governance_rule"]
    dimensions = review["reviewed_dimensions"].values()
    region = next(item for item in dimensions if item["column_name"] == "region_at_t0")

    assert region["segments"]
    for segment in region["segments"]:
        assert 0.0 <= segment["feature_missingness_pct"] <= 100.0
        assert 0.0 <= segment["score_coverage_pct"] <= 100.0
        assert segment["mature_qualification_yield_pct"] >= 0.0
        assert segment["unknown_immature_count"] >= 0
        assert segment["unsupported_risk_action"]


def test_plpt78_sec05_covers_both_documented_industry_and_region_dimensions():
    """SEC 05: dossier review includes both documented industry and region dimensions."""
    review = _load_dossier()["exclusionary_proxy_and_segment_review_sec05"]
    reviewed_columns = {
        item["column_name"] for item in review["reviewed_dimensions"].values()
    }

    assert {"industry_at_t0", "region_at_t0"} <= reviewed_columns


def test_plpt78_missing_evidence_is_rejected(tmp_path: Path):
    """Negative case: a missing evidence file is rejected by the shared loader."""
    with pytest.raises(AssertionError, match="Missing required evidence"):
        _require_nonempty_file(tmp_path / "missing-evidence.json")
