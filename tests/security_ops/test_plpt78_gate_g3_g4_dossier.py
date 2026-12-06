"""Tests cho PLPT-78 (PLPT-82): Kiểm tra đủ bằng chứng Gate G3/G4 DEL-03/SEC-05 & tài liệu governance."""

import json
from pathlib import Path

from scripts.audit.generate_gate_g3_dossier import build_gate_g3_g4_evidence_dossier
from src.monitoring.drift_monitor import record_seasonality_channel_note
from src.ops.backup_restore import AVAILABILITY_TARGET_PCT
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
    # Điểm 3 (SEC 07 / OPS 07): SLA 99.5%, RTO 4h, RPO 24h, backup 35 ngày & replay bắt buộc
    g4 = loaded["gate_g4_ops_and_exit_evidence"]
    assert g4["availability_target_pct"] == AVAILABILITY_TARGET_PCT == 99.5
    assert g4["rto_hours"] == 4
    assert g4["rpo_hours"] == 24
    assert g4["backup_retention_days"] == 35
    assert g4["restriction_and_deletion_replay_enforced"] is True
    assert g4["neutral_reader_verified"] is True
    pev = g4["portable_exit_verification"]
    assert pev["status"] == "VERIFIED"
    assert pev["neutral_reader"] == "python_stdlib_only"
    assert pev["tables_exported"] >= 1
    assert pev["export_manifest_sha256"]
    assert pev["checksum_mismatches"] == []
    assert pev["row_count_mismatches"] == []

    # Điểm 1: SEC 05 exclusionary proxy review động từ compute_sec05_proxy_review (6 nhóm + feature_justification_table)
    sec05 = loaded["sec_05_exclusionary_proxy_review"]
    assert sec05["no_unsupported_fairness_claim"] is True
    assert set(sec05["proxy_groups"].keys()) == {
        "region",
        "value_band",
        "channel",
        "product_family",
        "new_vs_returning",
        "industry",
    }
    assert sec05["total_records"] > 0
    fjt = sec05["feature_justification_table"]
    assert fjt["retained_count"] >= 13
    assert fjt["excluded_count"] >= 7
    assert len(fjt["retained_pre_t0_features"]) == fjt["retained_count"]
    assert len(fjt["excluded_sensitive_and_leakage_features"]) == fjt["excluded_count"]

    # Điểm 2: SEC 04 providers & subprocessors (9 hạng mục bắt buộc)
    sec04 = loaded["sec_04_providers_and_subprocessors"]
    assert sec04["requirements_count"] == 9
    assert "Vietnam" in sec04["processing_location"]
    assert "Vietnam" in sec04["storage_location"]
    assert "Vietnam" in sec04["support_location"]
    assert "Vietnam" in sec04["backup_location"]
    assert sec04["subprocessors"]["pilot_external_subprocessors"] == []
    assert sec04["subprocessors"]["pilot_external_llm_providers"] == []
    assert sec04["prohibit_unauthorized_reuse_and_external_training"] is True
    assert sec04["retention_and_deletion"]["proposed_operational_schedule"]["backup_rotation_days"] == 35
    assert sec04["tenant_isolation"]["shared_customer_database"] is False
    assert sec04["cross_border_conditions"]["default_cross_border_transfer"] is False
    assert sec04["reference"] == "docs/governance/vietnam_compliance_and_subprocessor_dossier.md"

    # Điểm 4: Part 8 / 10 / 13 phân tách Pilot 2/20 demo & 20/20 pytest vs. Gate G3 thật
    pilot_cls = loaded["pilot_evidence_classification"]
    assert pilot_cls["classification"] == "TECHNICAL_PIPELINE_VERIFICATION_ONLY"
    assert pilot_cls["demo_db_business_days"] == "2/20"
    assert pilot_cls["automated_test_20bd_pipeline_verified"] is True
    assert pilot_cls["gate_g3_real_local_data_20bd_met"] is False
    assert "Part 8" in pilot_cls["part_8_requirement"]
    assert "Part 13" in pilot_cls["part_13_non_substitution_rule"]

    # Điểm 5: OPS 06 seasonality/channel monitoring & Part 9 / Annex D manual triage
    ops06 = loaded["ops_06_seasonality_and_channel_monitoring"]
    assert ops06["status"] == "MONITORING_ACTIVE"
    assert ops06["auto_retrain_enabled"] is False
    assert ops06["auto_retrain_allowed"] is False
    assert isinstance(ops06["context_notes_count"], int)
    assert len(ops06["channel_mix_distribution"]) >= 1
    assert ops06["seasonality_and_channel_context"] is not None

    part9 = loaded["part_9_annex_d_manual_triage_and_emergency_continuity"]
    assert part9["ai_is_non_blocking_decision_support"] is True
    assert part9["post_recovery_reconciliation_required"] is True
    assert "docs/handover/operations_runbook.md" in part9["references"]
    assert "docs/handover/user_guide_5_roles.md" in part9["references"]

    # Điểm 6: SEC 01 / OPS 03 / SEC 07 / Annex F deployment decision
    annex_f = loaded["annex_f_deployment_decision"]
    rbac_scope = annex_f["rbac_and_pagination_verification_scope"]
    for surface in ("explanations", "exports", "training_datasets", "logs", "pagination"):
        assert rbac_scope[surface]["verified"] is True
    assert len(annex_f["sec_07_rights_handling_workflow"]["steps"]) >= 4
    model_impact = annex_f["trained_model_impact_controls"]
    assert model_impact["no_pii_in_model_weights"] is True
    assert model_impact["immediate_serving_suppression"] is True
    assert model_impact["no_auto_retrain"] is True
    assert model_impact["governed_manual_retrain_or_fallback_rules_baseline"] is True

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

    # Xác minh tệp artifact đã tái sinh đồng bộ đầy đủ 6 khối bắt buộc
    persisted_path = project_root / "artifacts" / "gate_g3" / "gate_g3_g4_evidence_dossier.json"
    assert persisted_path.exists()
    persisted = json.loads(persisted_path.read_text(encoding="utf-8"))
    for key in (
        "sec_04_providers_and_subprocessors",
        "sec_05_exclusionary_proxy_review",
        "pilot_evidence_classification",
        "ops_06_seasonality_and_channel_monitoring",
        "part_9_annex_d_manual_triage_and_emergency_continuity",
        "annex_f_deployment_decision",
    ):
        assert key in persisted
    assert "industry" in persisted["sec_05_exclusionary_proxy_review"]["proxy_groups"]
    assert "feature_justification_table" in persisted["sec_05_exclusionary_proxy_review"]
    assert persisted["gate_g4_ops_and_exit_evidence"]["availability_target_pct"] == 99.5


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
    record_seasonality_channel_note(
        temp_db,
        note_type="SEASONALITY",
        summary="Cao điểm đơn hàng cuối năm Q4 và sự kiện hội chợ ngành truyền động.",
        actor_role="DATA_STEWARD",
        channel="Trade Fair",
        seasonality_tag="Q4_PEAK",
    )
    out_json = tmp_path / "dossier_with_drill.json"
    dossier = build_gate_g3_g4_evidence_dossier(
        project_root=project_root,
        db_path=temp_db,
        output_path=out_json,
        baseline_on_time_rate=0.95,
        execute_recovery_drill=True,
        drill_restriction_events=[
            {"action": "BLOCK", "enquiry_id": "DOS-001", "account_key": "ACCT-DOS-1", "reason": "SEC 07 withdrawal"},
            {"action": "DELETE", "enquiry_id": "DOS-002", "account_key": "ACCT-DOS-2", "reason": "SEC 07 deletion"},
        ],
    )

    pilot = dossier["gate_g3_technical_evidence"]["pilot_20bd_summary"]
    assert pilot["baseline_on_time_rate"] == 0.95
    assert pilot["baseline_on_time_rate_status"] == "PROVIDED"

    g4 = dossier["gate_g4_ops_and_exit_evidence"]
    assert g4["availability_target_pct"] == 99.5
    assert g4["rto_hours"] == 4
    assert g4["rpo_hours"] == 24
    assert g4["backup_retention_days"] == 35
    assert g4["recovery_drills_recorded"] == 1
    assert g4["latest_recovery_drill"]["status"] == "PASSED"
    assert g4["latest_recovery_drill"]["availability_target_pct"] == 99.5
    assert g4["latest_recovery_drill"]["replayed_blocks"] >= 1
    assert g4["latest_recovery_drill"]["replayed_deletions"] >= 1
    assert g4["latest_recovery_drill"]["rto_passed"] is True
    assert g4["latest_recovery_drill"]["rpo_passed"] is True
    assert g4["latest_recovery_drill"]["api_locked_during_restore"] is True
    assert g4["neutral_reader_verified"] is True
    assert g4["portable_exit_verification"]["total_records_exported"] >= 2

    ops06 = dossier["ops_06_seasonality_and_channel_monitoring"]
    assert ops06["context_notes_count"] == 1
    assert ops06["auto_retrain_enabled"] is False
    assert len(ops06["recent_context_notes"]) == 1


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
