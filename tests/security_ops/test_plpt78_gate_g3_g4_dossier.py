"""Tests cho PLPT-78 (PLPT-82): Kiểm tra đủ bằng chứng Gate G3/G4 DEL-03/SEC-05 & tài liệu governance."""

import json
from pathlib import Path

from scripts.audit.generate_gate_g3_dossier import build_gate_g3_g4_evidence_dossier
from tests.control_fixtures.fixtures_data import create_clean_db, make_cf_row


def test_plpt78_gate_g3_g4_dossier_and_docs_completeness(tmp_path: Path):
    project_root = Path(__file__).resolve().parents[2]
    out_json = tmp_path / "gate_g3_g4_evidence_dossier.json"
    dossier = build_gate_g3_g4_evidence_dossier(project_root=project_root, output_path=out_json)

    assert out_json.exists()
    loaded = json.loads(out_json.read_text(encoding="utf-8"))
    assert dossier["dossier_version"] == loaded["dossier_version"]

    tech = loaded["gate_g3_technical_evidence"]
    assert tech["control_fixtures_status"] == "PASSED"
    assert tech["control_fixtures_passed"] == 40
    assert tech["workspace_latency_sla"]["target_p95_seconds"] == 3.0
    assert tech["batch_scoring_sla"]["target_minutes"] == 15
    assert tech["batch_scoring_sla"]["auto_retrain_enabled"] is False

    # Pilot baseline_on_time_rate default phải tường minh null + PENDING_REAL_PILOT_BASELINE
    pilot = tech["pilot_20bd_summary"]
    assert pilot["baseline_on_time_rate"] is None
    assert pilot["baseline_on_time_rate_status"] == "PENDING_REAL_PILOT_BASELINE"

    # Portable Exit neutral_reader_verified phải được xác minh thật (không hardcode)
    g4 = loaded["gate_g4_ops_and_exit_evidence"]
    assert g4["neutral_reader_verified"] is True
    pev = g4["portable_exit_verification"]
    assert pev["status"] == "VERIFIED"
    assert pev["neutral_reader"] == "python_stdlib_only"
    assert pev["tables_exported"] >= 1
    assert pev["export_manifest_sha256"]
    assert pev["checksum_mismatches"] == []
    assert pev["row_count_mismatches"] == []

    # SEC 05 exclusionary proxy review động từ compute_sec05_proxy_review
    sec05 = loaded["sec_05_exclusionary_proxy_review"]
    assert sec05["no_unsupported_fairness_claim"] is True
    assert set(sec05["proxy_groups"].keys()) == {
        "region",
        "value_band",
        "channel",
        "product_family",
        "new_vs_returning",
    }
    assert sec05["total_records"] > 0

    # 4 mục kiểm soát bảo mật & vận hành tách riêng, sửa typo OPS 08 -> OPS 06
    controls = loaded["security_and_ops_controls_checklist"]
    assert len(controls) == 4
    control_ids = {item["control_id"] for item in controls}
    assert control_ids == {"SEC-02", "SEC-01", "SEC-07", "OPS-06"}
    ops06_item = next(item for item in controls if item["control_id"] == "OPS-06")
    assert "OPS 06" in ops06_item["item"]
    assert "OPS 08" not in ops06_item["item"]
    assert "sec_05_review_checklist" not in loaded

    # Nhóm C: 4 điều kiện tiên quyết & giới hạn vận hành thực tế tại SongNhat
    prereqs = loaded["external_prerequisites_and_limitations"]
    assert len(prereqs) == 4
    prereq_categories = {p["category"] for p in prereqs}
    assert prereq_categories == {
        "REAL_DATA_60D_MATURE_FLOOR",
        "REAL_PILOT_20_BUSINESS_DAYS_AND_BASELINE",
        "USER_TRAINING_20_STAFF_AND_VIETNAM_LEGAL_SIGNOFF",
        "VIETNAM_CLOUD_SUBPROCESSOR_AND_PROD_SECRETS",
    }

    assert (project_root / "docs" / "governance" / "60_day_outcome_followup_plan.md").exists()
    assert (project_root / "docs" / "governance" / "pilot_evidence_and_gate_g3_g4_dossier.md").exists()
    assert (project_root / "docs" / "governance" / "vietnam_compliance_and_subprocessor_dossier.md").exists()
    assert (project_root / "docs" / "governance" / "gate_g1_g3_operational_limitations.md").exists()


def test_plpt78_dossier_real_recovery_drill_and_baseline_param(tmp_path: Path):
    project_root = Path(__file__).resolve().parents[2]
    temp_db = tmp_path / "dossier_drill.db"
    create_clean_db(
        temp_db,
        [
            make_cf_row(enquiry_id="DOS-001", account_key="ACCT-DOS-1"),
            make_cf_row(enquiry_id="DOS-002", account_key="ACCT-DOS-2"),
        ],
    )
    out_json = tmp_path / "dossier_with_drill.json"
    dossier = build_gate_g3_g4_evidence_dossier(
        project_root=project_root,
        db_path=temp_db,
        output_path=out_json,
        baseline_on_time_rate=0.95,
        execute_recovery_drill=True,
    )

    pilot = dossier["gate_g3_technical_evidence"]["pilot_20bd_summary"]
    assert pilot["baseline_on_time_rate"] == 0.95
    assert pilot["baseline_on_time_rate_status"] == "PROVIDED"

    g4 = dossier["gate_g4_ops_and_exit_evidence"]
    assert g4["recovery_drills_recorded"] == 1
    assert g4["latest_recovery_drill"]["status"] == "PASSED"
    assert g4["latest_recovery_drill"]["rto_passed"] is True
    assert g4["latest_recovery_drill"]["rpo_passed"] is True
    assert g4["latest_recovery_drill"]["api_locked_during_restore"] is True
    assert g4["neutral_reader_verified"] is True
    assert g4["portable_exit_verification"]["total_records_exported"] >= 2


def test_plpt78_dossier_neutral_reader_not_hardcoded_when_db_missing(tmp_path: Path):
    project_root = Path(__file__).resolve().parents[2]
    missing_db = tmp_path / "does_not_exist.db"
    out_json = tmp_path / "dossier_missing_db.json"
    dossier = build_gate_g3_g4_evidence_dossier(
        project_root=project_root,
        db_path=missing_db,
        output_path=out_json,
    )
    g4 = dossier["gate_g4_ops_and_exit_evidence"]
    assert g4["neutral_reader_verified"] is False
    assert g4["portable_exit_verification"]["status"] == "DATABASE_NOT_FOUND"
