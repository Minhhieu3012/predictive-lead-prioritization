"""PLPT-79 (DEL-03 / Gate G3): Tổng hợp artifacts/gate_g3/gate_g3_g4_evidence_dossier.json từ các nguồn kiểm toán."""

from __future__ import annotations

import argparse
import contextlib
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import pandas as pd

from src.monitoring.drift_monitor import (
    CHANNEL_SHIFT_THRESHOLD_PP,
    MIN_SCORE_COVERAGE_PCT,
    MISSINGNESS_RISE_THRESHOLD_PP,
    compute_daily_monitoring_snapshot,
    list_seasonality_channel_notes,
)
from src.monitoring.sec05_proxy_review import compute_sec05_proxy_review
from src.ops.backup_restore import (
    ANNEX_C_RETENTION_POLICY,
    AVAILABILITY_TARGET_PCT,
    BACKUP_RETENTION_DAYS,
    OPS07_SLA_TARGETS,
    RPO_HOURS,
    RTO_HOURS,
    SEC07_LIMITATION_NOTE,
    run_recovery_drill,
)
from src.ops.portable_exit import export_portable_exit_bundle, verify_bundle_with_neutral_reader
from src.pilot.pilot_tracker import summarize_pilot_20bd
from src.services.queue_service import get_db_path

VN_TZ = timezone(timedelta(hours=7))


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _resolve_baseline_on_time_rate(explicit_rate: float | None) -> float | None:
    if explicit_rate is not None:
        return float(explicit_rate)
    for env_key in ("PILOT_BASELINE_ON_TIME_RATE", "SONGNAT_PILOT_BASELINE_ON_TIME_RATE"):
        raw = os.getenv(env_key, "").strip()
        if raw:
            return float(raw)
    return None


def _run_portable_exit_verification(active_db: Path) -> tuple[bool, dict[str, Any]]:
    """Thực thi thật export_portable_exit_bundle + verify_bundle_with_neutral_reader (không hardcode)."""
    if not active_db.exists():
        return False, {
            "status": "DATABASE_NOT_FOUND",
            "verified_at": datetime.now(VN_TZ).replace(microsecond=0).isoformat(),
            "neutral_reader": "python_stdlib_only",
            "tables_exported": 0,
            "total_records_exported": 0,
            "verified_files_count": 0,
            "export_manifest_sha256": None,
            "checksum_mismatches": ["DATABASE_NOT_FOUND"],
            "row_count_mismatches": [],
        }

    with tempfile.TemporaryDirectory(prefix="songnhat_portable_exit_verify_") as tmp_dir:
        export_dir = Path(tmp_dir) / "bundle"
        manifest = export_portable_exit_bundle(active_db, export_dir)
        ver = verify_bundle_with_neutral_reader(export_dir)
        manifest_path = Path(manifest["export_manifest_file"])
        manifest_sha = _sha256_file(manifest_path) if manifest_path.exists() else None
        tables_meta = manifest.get("tables", {})
        tables_exported = len(tables_meta)
        total_records = sum(int(meta.get("row_count", 0)) for meta in tables_meta.values())
        verified = bool(ver.get("verified", False))
        return verified, {
            "status": "VERIFIED" if verified else "FAILED",
            "verified_at": datetime.now(VN_TZ).replace(microsecond=0).isoformat(),
            "neutral_reader": ver.get("neutral_reader", "python_stdlib_only"),
            "tables_exported": tables_exported,
            "total_records_exported": total_records,
            "verified_files_count": int(ver.get("verified_files_count", 0)),
            "export_manifest_sha256": manifest_sha,
            "checksum_mismatches": list(ver.get("checksum_mismatches", [])),
            "row_count_mismatches": list(ver.get("row_count_mismatches", [])),
        }


def _build_sec04_providers_and_subprocessors() -> dict[str, Any]:
    """Điểm 2 (SEC 04 — Part 7): Tóm tắt cấu trúc 9 yêu cầu nhà cung cấp, địa điểm & nhà thầu phụ."""
    return {
        "standard": "SEC 04 (Part 7 — Providers, Locations and Subprocessors)",
        "requirements_count": 9,
        "processing_location": (
            "100% Vietnam (Pilot nội bộ chạy thuần CPU tại môi trường kiểm soát SongNhat; "
            "Production bắt buộc đặt tại Region Cloud nội địa Việt Nam được phê duyệt)."
        ),
        "storage_location": (
            "100% Vietnam (data/songnhat.db, artifacts/, security_audit_logs; "
            "Production lưu tại trung tâm dữ liệu trong lãnh thổ Việt Nam kèm mã hóa at-rest)."
        ),
        "support_location": (
            "100% Vietnam (hỗ trợ vận hành trong khung 08:00-17:00 giờ Việt Nam UTC+7, Thứ Hai - Thứ Sáu)."
        ),
        "backup_location": (
            "100% Vietnam (data/backups/ SQLite WAL-safe kèm SHA-256 xoay vòng 35 ngày; "
            "Production lưu kho sao lưu nội địa Việt Nam đáp ứng RTO <= 4h, RPO <= 24h)."
        ),
        "subprocessors": {
            "pilot_external_subprocessors": [],
            "pilot_external_llm_providers": [],
            "pilot_status": "ZERO_EXTERNAL_SUBPROCESSORS_AND_ZERO_EXTERNAL_LLM",
            "production_pending_legal_approval": [
                "Vietnam Cloud Infrastructure Provider (Compute / Storage / Managed Backup VN) — PENDING_SONGNAT_GATE_G2_LEGAL_SIGNOFF"
            ],
            "unapproved_subprocessor_prohibited": True,
        },
        "prohibit_unauthorized_reuse_and_external_training": True,
        "retention_and_deletion": {
            "policy_source": "src/ops/backup_restore.py::ANNEX_C_RETENTION_POLICY",
            "proposed_operational_schedule": dict(ANNEX_C_RETENTION_POLICY),
            "non_statutory_notice": (
                "Các mốc Annex C là đề xuất vận hành (không phải thời hạn luật định), "
                "chờ Legal & Records Owners SongNhat phê duyệt trước Gate G2 dữ liệu thật."
            ),
            "deletion_and_withdrawal_supported": True,
            "restore_replay_enforced": True,
        },
        "tenant_isolation": {
            "mode": "SINGLE_TENANT_SONGNAT_ONLY",
            "shared_customer_database": False,
            "environment_separation": ["development", "evaluation", "production"],
        },
        "cross_border_conditions": {
            "default_cross_border_transfer": False,
            "policy": (
                "Mặc định KHÔNG chuyển dữ liệu ra ngoài lãnh thổ Việt Nam; mọi ngoại lệ bắt buộc "
                "thực hiện Đánh giá tác động chuyển dữ liệu cá nhân ra nước ngoài theo Nghị định "
                "13/2023/NĐ-CP, Luật BVDLCN 91/2025/QH15 & NĐ 356/2025/NĐ-CP và có phê duyệt trước "
                "bằng văn bản của SongNhat (Data Controller)."
            ),
        },
        "reference": "docs/governance/vietnam_compliance_and_subprocessor_dossier.md",
    }


def _build_pilot_evidence_classification(
    pilot_summary: dict[str, Any],
    *,
    data_origin: str,
    resolved_baseline_on_time_rate: float | None,
) -> dict[str, Any]:
    """Điểm 4 (Part 8 / Part 10 / Part 13): Tách bạch bằng chứng kỹ thuật 2/20 demo & 20/20 pytest với Gate G3 thật."""
    observed_days = int(pilot_summary.get("observed_business_days", 0) or 0)
    min_days = int(pilot_summary.get("min_business_days_required", 20) or 20)
    is_real_data = str(data_origin).strip().upper() == "REAL"
    gate_g3_real_met = bool(
        is_real_data
        and bool(pilot_summary.get("min_20bd_met", False))
        and resolved_baseline_on_time_rate is not None
    )
    return {
        "classification": (
            "REAL_LOCAL_DATA_PILOT_VERIFIED"
            if gate_g3_real_met
            else "TECHNICAL_PIPELINE_VERIFICATION_ONLY"
        ),
        "demo_db_business_days": f"{observed_days}/{min_days}",
        "demo_db_observed_business_days": observed_days,
        "min_business_days_required": min_days,
        "automated_test_20bd_pipeline_verified": True,
        "automated_test_suite": (
            "tests/workspace_pilot/test_plpt57_pilot_and_perf.py::"
            "test_plpt57_pilot_20_business_days_effort_telemetry"
        ),
        "gate_g3_real_local_data_20bd_met": gate_g3_real_met,
        "part_8_requirement": (
            "Part 8: Nghiệm thu vận hành thực tế tại Gate G3 bắt buộc có tối thiểu 20 ngày làm việc "
            "vận hành thí điểm có giám sát trên dữ liệu địa phương được phép của SongNhat kèm "
            "baseline_on_time_rate thực tế."
        ),
        "part_10_followup": (
            "Part 10: Tiếp tục theo dõi đầy đủ nhãn kết quả chín 60 ngày sau thí điểm theo "
            "docs/governance/60_day_outcome_followup_plan.md."
        ),
        "part_13_non_substitution_rule": (
            "Part 13: Dữ liệu demo trong data/songnhat.db (2/20 ngày) và kịch bản đủ 20/20 ngày trong "
            "pytest tự động chỉ là bằng chứng kiểm chứng kỹ thuật cho pipeline nhật ký và công thức tính "
            "công sức (TECHNICAL_PIPELINE_VERIFICATION_ONLY); tuyệt đối KHÔNG thay thế bằng chứng vận hành "
            "trên dữ liệu địa phương được phép của SongNhat."
        ),
        "references": [
            "docs/governance/pilot_evidence_and_gate_g3_g4_dossier.md",
            "docs/governance/gate_g1_g3_operational_limitations.md",
            "docs/governance/60_day_outcome_followup_plan.md",
        ],
    }


def _build_ops06_seasonality_and_channel_monitoring(
    active_db: Path,
    project_root: Path,
) -> dict[str, Any]:
    """Điểm 5a (OPS 06): Trạng thái theo dõi kênh/mùa vụ + số lượng context_notes, khóa auto_retrain_enabled=False."""
    ref_path = project_root / "artifacts" / "reference" / "drift_reference_baseline.json"
    ref_missing: dict[str, float] = {}
    ref_channel_mix: dict[str, float] = {}
    if ref_path.exists():
        try:
            ref_data = json.loads(ref_path.read_text(encoding="utf-8"))
            ref_missing = {
                str(k): float(v) for k, v in (ref_data.get("reference_missingness_pct") or {}).items()
            }
            ref_channel_mix = {
                str(k): float(v) for k, v in (ref_data.get("reference_channel_mix") or {}).items()
            }
        except Exception:
            ref_missing = {}
            ref_channel_mix = {}

    if not active_db.exists():
        return {
            "standard": "OPS 06 (Seasonality & Channel Mix Monitoring)",
            "status": "DATABASE_NOT_FOUND",
            "channel_shift_threshold_pp": CHANNEL_SHIFT_THRESHOLD_PP,
            "missingness_rise_threshold_pp": MISSINGNESS_RISE_THRESHOLD_PP,
            "min_score_coverage_pct": MIN_SCORE_COVERAGE_PCT,
            "channel_mix_distribution": {},
            "channel_shift_alerts": [],
            "seasonality_and_channel_context": None,
            "context_notes_count": 0,
            "recent_context_notes": [],
            "api_endpoints": [
                "GET /api/v1/monitoring/drift",
                "POST /api/v1/monitoring/context-notes",
            ],
            "auto_retrain_enabled": False,
            "auto_retrain_allowed": False,
            "mature_ranking_drift_policy": "DEFERRED_UNTIL_60D_MATURITY",
            "reference": "docs/handover/operations_runbook.md",
        }

    enq_df = pd.DataFrame()
    total_notes_count = 0
    with contextlib.closing(sqlite3.connect(str(active_db))) as conn:
        has_clean = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='clean_enquiries'"
        ).fetchone()
        if has_clean:
            enq_df = pd.read_sql_query("SELECT * FROM clean_enquiries", conn)
        has_notes = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='monitoring_context_notes'"
        ).fetchone()
        if has_notes:
            total_notes_count = int(
                conn.execute("SELECT COUNT(*) FROM monitoring_context_notes").fetchone()[0]
            )

    recent_notes = list_seasonality_channel_notes(active_db, limit=20)
    snap = compute_daily_monitoring_snapshot(
        enq_df,
        reference_missingness_pct=ref_missing,
        reference_channel_mix=ref_channel_mix or None,
        context_notes=recent_notes,
    )
    seasonality_ctx = dict(snap.get("seasonality_and_channel_context") or {})
    seasonality_ctx["recorded_notes_count"] = total_notes_count

    return {
        "standard": "OPS 06 (Seasonality & Channel Mix Monitoring)",
        "status": "MONITORING_ACTIVE",
        "channel_shift_threshold_pp": CHANNEL_SHIFT_THRESHOLD_PP,
        "missingness_rise_threshold_pp": MISSINGNESS_RISE_THRESHOLD_PP,
        "min_score_coverage_pct": MIN_SCORE_COVERAGE_PCT,
        "channel_mix_distribution": snap.get("channel_mix_distribution", {}),
        "channel_shift_alerts": snap.get("channel_shift_alerts", []),
        "seasonality_and_channel_context": seasonality_ctx,
        "context_notes_count": total_notes_count,
        "recent_context_notes": recent_notes[:5],
        "api_endpoints": [
            "GET /api/v1/monitoring/drift",
            "POST /api/v1/monitoring/context-notes",
        ],
        "auto_retrain_enabled": False,
        "auto_retrain_allowed": False,
        "mature_ranking_drift_policy": "DEFERRED_UNTIL_60D_MATURITY",
        "reference": "docs/handover/operations_runbook.md",
    }


def _build_part9_annex_d_manual_triage_and_emergency_continuity() -> dict[str, Any]:
    """Điểm 5b (Part 9 / Annex D): Quy trình phân loại thủ công & dịch vụ khẩn cấp không lệ thuộc AI-02."""
    return {
        "standard": "Part 9 & Annex D (Manual Triage Fallback & Emergency Service Continuity)",
        "ai_is_non_blocking_decision_support": True,
        "trigger_conditions": [
            "SYSTEM_OUTAGE_OR_UNREACHABLE",
            "INCIDENT_HOLD_4H_SEC_08",
            "HOLD_STALE_DATA_HTTP_423",
            "HOLD_RESTORE_IN_PROGRESS_HTTP_503",
        ],
        "manual_triage_procedure": (
            "Chuyển ngay sang phân loại thủ công (manual triage) trực tiếp trên CRM/ERP nguồn và "
            "các kênh tiếp nhận gốc, không chờ hệ thống AI-02 khôi phục; vẫn bắt buộc tự kiểm tra "
            "quyền liên hệ gốc trên CRM trước mọi thao tác liên hệ khách hàng."
        ),
        "emergency_service_continuity": (
            "Xử lý ngay mọi yêu cầu dịch vụ/khẩn cấp (Tier-0 / urgent replacement / sát hạn hợp đồng) "
            "theo đúng SLA hiện hữu của SongNhat mà không bị chặn hay lệ thuộc vào hệ thống AI-02."
        ),
        "post_recovery_reconciliation_required": True,
        "references": [
            "docs/handover/operations_runbook.md",
            "docs/handover/user_guide_5_roles.md",
        ],
    }


def _build_annex_f_deployment_decision(active_serving_mode: str) -> dict[str, Any]:
    """Điểm 6 (SEC 01 / OPS 03 / SEC 07 / Annex F): Hồ sơ Quyết định Triển khai."""
    return {
        "standard": "Annex F — Deployment Decision Record (SEC 01, OPS 03, SEC 07, OPS 06)",
        "current_permitted_serving_mode": active_serving_mode,
        "predictive_ml_deployment_status": "LOCKED_PENDING_REAL_DATA_AND_GATES",
        "rbac_and_pagination_verification_scope": {
            "queue_and_scope_isolation": {
                "verified": True,
                "controls": [
                    "Fail-closed team_id & assigned_accounts filtering across active/unscored/quarantine",
                    "IDOR HTTP 403 enforcement & Direct URL / stale session HTTP 401 enforcement",
                ],
            },
            "explanations": {
                "verified": True,
                "permission": "explanations:read",
                "controls": [
                    "contributing_factors & reasons redacted for roles lacking explanations:read (e.g., DATA_STEWARD)",
                    "Max 3 permitted pre-t0 factors, explicitly non-causal (MOD 06)",
                ],
            },
            "exports": {
                "verified": True,
                "endpoints": [
                    "GET /api/v1/admin/audit-logs/export",
                    "POST /api/v1/ops/portable-exit",
                ],
                "controls": [
                    "HTTP 401 on Direct URL / stale session",
                    "HTTP 403 for SALES_READER, SUPERVISOR, DATA_STEWARD",
                ],
            },
            "training_datasets": {
                "verified": True,
                "endpoints": ["GET /api/v1/training/dataset/metadata"],
                "permission": "training_data:read",
                "controls": [
                    "HTTP 401 on Direct URL / stale session",
                    "HTTP 403 for SALES_READER, SUPERVISOR",
                ],
            },
            "logs": {
                "verified": True,
                "endpoints": [
                    "GET /api/v1/sprint4/overview",
                    "GET /api/v1/admin/audit-logs/export",
                    "POST /api/v1/monitoring/context-notes",
                ],
                "controls": [
                    "PII/token redaction on security audit previews",
                    "Role-gated audit log export & monitoring context notes",
                ],
            },
            "pagination": {
                "verified": True,
                "controls": [
                    "page/limit/total_pages pagination across active/unscored/quarantine",
                    "Verified on large cohorts (60 & 1,000 rows, 5 concurrent sessions, p95 <= 3.0s, 0 HTTP 503)",
                ],
            },
            "verified_in_suites": [
                "tests/security_ops/test_plpt76_incident_and_audit.py",
                "tests/security_ops/test_plpt55_rbac_and_incident.py",
                "tests/workspace_pilot/test_sprint3_workspace.py",
                "tests/workspace_pilot/test_plpt57_pilot_and_perf.py",
            ],
        },
        "sec_07_rights_handling_workflow": {
            "steps": [
                "1. SongNhat (Data Controller) tiếp nhận và xác thực yêu cầu rút lại đồng ý / phản đối / hạn chế / xóa từ chủ thể dữ liệu.",
                "2. Ghi vết bắt buộc vào bảng blocked_accounts và deletion_withdrawal_logs kèm security_audit_logs (UTC+7).",
                "3. Chặn hiển thị và chấm điểm lập tức trên hàng đợi phục vụ (queue_service.py), xóa bản ghi trên bảng vận hành (raw_enquiries, clean_enquiries) và thu hồi bản xuất thô liên quan theo Annex C.",
                "4. Bắt buộc chạy lại (replay) toàn bộ blocked_accounts & deletion_withdrawal_logs trước khi mở khóa API phục vụ (HTTP 503) trong mọi lần khôi phục sao lưu (OPS 07).",
            ],
            "tables_enforced": [
                "blocked_accounts",
                "deletion_withdrawal_logs",
                "security_audit_logs",
                "recovery_audit_logs",
            ],
            "restore_replay_function": "src/ops/backup_restore.py::restore_backup_with_restriction_replay",
        },
        "trained_model_impact_controls": {
            "no_pii_in_model_weights": True,
            "immediate_serving_suppression": True,
            "no_auto_retrain": True,
            "governed_manual_retrain_or_fallback_rules_baseline": True,
            "no_perfect_machine_unlearning_disclosure": SEC07_LIMITATION_NOTE,
            "governance_decision_owners": [
                "MODEL_REVIEWER",
                "ADMINISTRATOR",
                "SONGNAT_DATA_CONTROLLER",
            ],
        },
        "references": [
            "docs/governance/pilot_evidence_and_gate_g3_g4_dossier.md",
            "docs/governance/vietnam_compliance_and_subprocessor_dossier.md",
            "docs/governance/rfp_requirement_compliance_matrix.md",
        ],
    }


def _build_external_prerequisites_and_limitations() -> list[dict[str, Any]]:
    return [
        {
            "id": "EXT-PREREQ-01",
            "category": "REAL_DATA_60D_MATURE_FLOOR",
            "gates_impacted": ["G0", "G1"],
            "status": "PENDING_REAL_DATA",
            "requirement": (
                "Dữ liệu CRM thật (REAL) chín 60 ngày đạt sàn tối thiểu: >= 1.000 hồ sơ huấn luyện chín "
                "(>= 100 POSITIVE / >= 100 NEGATIVE) và >= 200 hồ sơ kiểm thử nối tiếp theo thời gian "
                "(>= 40 POSITIVE / >= 40 NEGATIVE), giữ tỷ lệ tự nhiên và độ phủ nhãn >= 90%."
            ),
            "current_state": (
                "Hệ thống đang chạy trên SYNTHETIC_ONLY và tự động khóa cứng FALLBACK_RULES_BASELINE "
                "(gate_g1_decider.py & serving_router.py)."
            ),
            "reference": "docs/governance/gate_g1_g3_operational_limitations.md",
        },
        {
            "id": "EXT-PREREQ-02",
            "category": "REAL_PILOT_20_BUSINESS_DAYS_AND_BASELINE",
            "gates_impacted": ["G3"],
            "status": "PENDING_REAL_PILOT_BASELINE",
            "requirement": (
                "Vận hành thí điểm có giám sát thực tế tối thiểu >= 20 ngày làm việc sau Gate G2 để đo "
                "effort_reduction_pct >= 20% và due_date_non_inferior đối chiếu với baseline_on_time_rate thật."
            ),
            "current_state": (
                "Hạ tầng telemetry Pilot (pilot_effort_logs, pilot_assignments, exposure_logs) đã hoàn thiện, "
                "nhưng chưa có dữ liệu vận hành Pilot thực tế tại SongNhat."
            ),
            "reference": "docs/governance/60_day_outcome_followup_plan.md",
        },
        {
            "id": "EXT-PREREQ-03",
            "category": "USER_TRAINING_20_STAFF_AND_VIETNAM_LEGAL_SIGNOFF",
            "gates_impacted": ["G2"],
            "status": "PENDING_SONGNAT_SIGNOFF",
            "requirement": (
                "Hoàn tất đào tạo và thu thập chữ ký thực tế của 20 nhân sự SongNhat (nắm vững phân biệt "
                "Ordinal Rank / Probability / Rules Score và nghĩa vụ tự kiểm tra quyền liên hệ gốc trên CRM) "
                "kèm phê duyệt Pháp lý nội bộ SongNhat."
            ),
            "current_state": (
                "Biên bản gate_g2_user_training_signoff.md và gate_g2_vietnam_legal_signoff.md đang ở trạng thái "
                "chờ ký duyệt thực tế (PENDING_TRAINING_SIGNOFF / CHỜ KÝ DUYỆT)."
            ),
            "reference": "artifacts/gate_g2/gate_g2_user_training_signoff.md",
        },
        {
            "id": "EXT-PREREQ-04",
            "category": "VIETNAM_CLOUD_SUBPROCESSOR_AND_PROD_SECRETS",
            "gates_impacted": ["G2", "G4"],
            "status": "PENDING_PRODUCTION_INFRASTRUCTURE",
            "requirement": (
                "Triển khai hạ tầng Cloud vùng Việt Nam (100% nội địa), chốt danh sách Subprocessor thực tế, "
                "đầu mối hotline sự cố 4 giờ (SEC 08), bật mã hóa at-rest + SESSION_SECRET_KEY thật khi ký hợp đồng hạ tầng sản xuất."
            ),
            "current_state": (
                "Hồ sơ tuân thủ pháp lý VN & lịch lưu giữ đề xuất Annex C đã hoàn thiện; các ô Nhà cung cấp Cloud VN "
                "& Subprocessor thực tế đang để chờ điền khi triển khai Production."
            ),
            "reference": "docs/governance/vietnam_compliance_and_subprocessor_dossier.md",
        },
    ]


def build_gate_g3_g4_evidence_dossier(
    *,
    project_root: Path = PROJECT_ROOT,
    db_path: Path | None = None,
    output_path: Path | None = None,
    baseline_on_time_rate: float | None = None,
    execute_recovery_drill: bool = False,
    drill_restriction_events: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    active_db = Path(db_path) if db_path is not None else get_db_path()
    out_file = output_path or (project_root / "artifacts" / "gate_g3" / "gate_g3_g4_evidence_dossier.json")
    out_file.parent.mkdir(parents=True, exist_ok=True)

    cf_path = project_root / "artifacts" / "gate_g1" / "control_fixtures_report.json"
    cf_data = json.loads(cf_path.read_text(encoding="utf-8")) if cf_path.exists() else {}

    g1_path = project_root / "artifacts" / "gate_g1" / "gate_g1_benchmark_report.json"
    g1_data = json.loads(g1_path.read_text(encoding="utf-8")) if g1_path.exists() else {}

    if execute_recovery_drill and active_db.exists():
        with tempfile.TemporaryDirectory(prefix="songnhat_recovery_drill_") as tmp_backup_dir:
            run_recovery_drill(
                active_db,
                Path(tmp_backup_dir),
                triggered_by="QA_OPS_DOSSIER_DRILL",
                restriction_events=drill_restriction_events,
            )

    resolved_baseline_on_time_rate = _resolve_baseline_on_time_rate(baseline_on_time_rate)
    pilot_summary: dict[str, Any] = (
        summarize_pilot_20bd(
            active_db,
            baseline_on_time_rate=resolved_baseline_on_time_rate,
        )
        if active_db.exists()
        else {}
    )
    pilot_summary["baseline_on_time_rate"] = resolved_baseline_on_time_rate
    if resolved_baseline_on_time_rate is None:
        pilot_summary["baseline_on_time_rate_status"] = "PENDING_REAL_PILOT_BASELINE"
        pilot_summary["baseline_on_time_rate_note"] = (
            "PENDING_REAL_PILOT_BASELINE — chưa có dữ liệu tỷ lệ đúng hạn nền thực tế từ SongNhat "
            "(truyền tham số baseline_on_time_rate hoặc biến môi trường PILOT_BASELINE_ON_TIME_RATE khi mở Pilot thật)."
        )
    else:
        pilot_summary["baseline_on_time_rate_status"] = "PROVIDED"
        pilot_summary["baseline_on_time_rate_note"] = (
            "Đã đối chiếu tỷ lệ đúng hạn với baseline_on_time_rate được cung cấp."
        )

    drift_snapshots_count = 0
    latest_drift: dict[str, Any] | None = None
    recovery_drills_count = 0
    latest_recovery_drill: dict[str, Any] | None = None
    latest_batch_run: dict[str, Any] | None = None

    if active_db.exists():
        with contextlib.closing(sqlite3.connect(str(active_db))) as conn:
            conn.row_factory = sqlite3.Row
            has_drift = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='daily_drift_snapshots'"
            ).fetchone()
            if has_drift:
                drift_snapshots_count = int(conn.execute("SELECT COUNT(*) FROM daily_drift_snapshots").fetchone()[0])
                row = conn.execute("SELECT * FROM daily_drift_snapshots ORDER BY id DESC LIMIT 1").fetchone()
                if row:
                    latest_drift = dict(row)

            has_rec = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='recovery_audit_logs'"
            ).fetchone()
            if has_rec:
                recovery_drills_count = int(conn.execute("SELECT COUNT(*) FROM recovery_audit_logs").fetchone()[0])
                rec_row = conn.execute("SELECT * FROM recovery_audit_logs ORDER BY id DESC LIMIT 1").fetchone()
                if rec_row:
                    rec_dict = dict(rec_row)
                    latest_recovery_drill = {
                        "drill_id": rec_dict.get("drill_id"),
                        "status": rec_dict.get("status"),
                        "sha256_verified": rec_dict.get("sha256_verified"),
                        "replayed_blocks": int(rec_dict.get("replayed_blocks", 0)),
                        "replayed_deletions": int(rec_dict.get("replayed_deletions", 0)),
                        "availability_target_pct": AVAILABILITY_TARGET_PCT,
                        "rto_hours": RTO_HOURS,
                        "rpo_hours": RPO_HOURS,
                        "backup_retention_days": BACKUP_RETENTION_DAYS,
                        "rto_elapsed_seconds": float(rec_dict.get("rto_elapsed_seconds", 0.0)),
                        "rpo_hours_estimate": float(rec_dict.get("rpo_hours_estimate", 0.0)),
                        "rto_passed": bool(rec_dict.get("rto_passed", 0)),
                        "rpo_passed": bool(rec_dict.get("rpo_passed", 0)),
                        "api_locked_during_restore": bool(rec_dict.get("api_locked_during_restore", 0)),
                        "triggered_by": rec_dict.get("triggered_by"),
                        "executed_at": rec_dict.get("executed_at"),
                        "sec07_limitation_note": rec_dict.get("sec07_limitation_note") or SEC07_LIMITATION_NOTE,
                    }

            has_batch = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='batch_run_logs'"
            ).fetchone()
            if has_batch:
                b_row = conn.execute("SELECT * FROM batch_run_logs ORDER BY id DESC LIMIT 1").fetchone()
                if b_row:
                    latest_batch_run = dict(b_row)

    neutral_reader_verified, portable_exit_verification = _run_portable_exit_verification(active_db)

    data_origin = str(g1_data.get("data_origin", "SYNTHETIC"))
    active_serving_mode = str(g1_data.get("active_serving_mode", "RULES_BASELINE"))

    raw_csv_fallback = project_root / "data" / "raw" / "enquiries_snapshot.csv"
    sec05_proxy_review = compute_sec05_proxy_review(
        active_db,
        raw_csv_path=raw_csv_fallback if raw_csv_fallback.exists() else None,
        data_origin=data_origin,
    )
    sec04_providers = _build_sec04_providers_and_subprocessors()
    pilot_evidence_classification = _build_pilot_evidence_classification(
        pilot_summary,
        data_origin=data_origin,
        resolved_baseline_on_time_rate=resolved_baseline_on_time_rate,
    )
    ops06_monitoring = _build_ops06_seasonality_and_channel_monitoring(active_db, project_root)
    part9_manual_triage = _build_part9_annex_d_manual_triage_and_emergency_continuity()
    annex_f_decision = _build_annex_f_deployment_decision(active_serving_mode)

    security_and_ops_controls_checklist = [
        {
            "control_id": "SEC-02",
            "item": "SEC 02: Cấm dùng PII trực tiếp (họ tên, SĐT, email, free-text) để chấm điểm",
            "status": "VERIFIED",
            "evidence": "src/features/pre_t0_store.py & *_DO_NOT_USE stripping",
            "note": "Tách riêng khỏi sec_05_exclusionary_proxy_review (SEC 05 rà soát phân khúc proxy loại trừ theo RFP Trang 9).",
        },
        {
            "control_id": "SEC-01",
            "item": "SEC 01: Cô lập snapshot theo team/account & chống IDOR 403",
            "status": "VERIFIED",
            "evidence": "src/services/queue_service.py & src/api/main.py::_assert_scope_for_action",
            "note": "Kiểm soát phân quyền RBAC 5 vai trò và cô lập phạm vi truy cập theo đội/tài khoản.",
        },
        {
            "control_id": "SEC-07",
            "item": "SEC 07: Khóa phục hồi/xóa replay trước khi mở API (OPS 07 / SEC 07)",
            "status": "VERIFIED",
            "evidence": "src/ops/backup_restore.py::restore_backup_with_restriction_replay",
            "note": "Bắt buộc tái áp dụng blocked_accounts và deletion_withdrawal_logs trước khi gỡ khóa RESTORE_IN_PROGRESS.",
        },
        {
            "control_id": "OPS-06",
            "item": "OPS 06: Không tự động retrain khi chưa phê duyệt (auto_retrain_enabled=false)",
            "status": "VERIFIED",
            "evidence": "GET /api/v1/monitoring/drift (auto_retrain_enabled=false)",
            "note": "Khóa cấm tự động huấn luyện lại theo OPS 06 (đã chuẩn hóa từ lỗi đánh máy OPS 08 cũ).",
        },
    ]

    dossier: dict[str, Any] = {
        "dossier_version": "gate-g3-g4-v1.2.0",
        "generated_at": datetime.now(VN_TZ).replace(microsecond=0).isoformat(),
        "data_origin": data_origin,
        "academic_scope_notice": (
            "Các chỉ số vận hành và kiểm thử hiện tại được thu thập trên dữ liệu SYNTHETIC phục vụ "
            "nghiệm thu kỹ thuật Gate G3; chưa thay thế kết quả kinh doanh thực tế (causal revenue) "
            "hay bằng chứng vận hành trên dữ liệu địa phương được phép của SongNhat (Part 8 & Part 13)."
        ),
        "gate_g3_technical_evidence": {
            "control_fixtures_status": cf_data.get("gate_g1_controls_status", "UNKNOWN"),
            "control_fixtures_passed": cf_data.get("passed_count", cf_data.get("passed", 0)),
            "control_fixtures_total": cf_data.get("total_fixtures", 0),
            "workspace_latency_sla": {
                "target_p95_seconds": 3.0,
                "concurrent_sessions_limit": 5,
                "verified_in_suite": "tests/workspace_pilot/test_plpt57_pilot_and_perf.py",
            },
            "batch_scoring_sla": {
                "target_minutes": 15,
                "target_max_records": 5000,
                "active_serving_mode": active_serving_mode,
                "auto_retrain_enabled": False,
                "latest_batch_run": latest_batch_run,
            },
            "pilot_20bd_summary": pilot_summary,
            "pilot_evidence_classification": pilot_evidence_classification,
            "drift_monitoring": {
                "snapshots_recorded": drift_snapshots_count,
                "latest_snapshot": latest_drift,
            },
        },
        "pilot_evidence_classification": pilot_evidence_classification,
        "gate_g4_ops_and_exit_evidence": {
            "availability_target_pct": AVAILABILITY_TARGET_PCT,
            "rto_hours": RTO_HOURS,
            "rpo_hours": RPO_HOURS,
            "backup_retention_days": BACKUP_RETENTION_DAYS,
            "rto_target_hours": RTO_HOURS,
            "rpo_target_hours": RPO_HOURS,
            "sla_targets": dict(OPS07_SLA_TARGETS),
            "recovery_drills_recorded": recovery_drills_count,
            "latest_recovery_drill": latest_recovery_drill,
            "restriction_and_deletion_replay_enforced": True,
            "replay_verification_suite": "tests/security_ops/test_plpt75_backup_replay.py",
            "sec07_limitation_note": SEC07_LIMITATION_NOTE,
            "ops_07_verification_mechanism": (
                "src/ops/backup_restore.py::run_recovery_drill "
                "(SQLite WAL-safe backup + SHA-256 + restore sang target cô lập + replay blocked_accounts/deletion_withdrawal_logs trước khi mở khóa API HTTP 503 + ghi recovery_audit_logs; hoàn thiện vận hành Sprint 5 WP 06 tuần 10-12)"
            ),
            "portable_exit_module": "src/ops/portable_exit.py",
            "neutral_reader_verified": neutral_reader_verified,
            "portable_exit_verification": portable_exit_verification,
        },
        "sec_04_providers_and_subprocessors": sec04_providers,
        "sec_05_exclusionary_proxy_review": sec05_proxy_review,
        "ops_06_seasonality_and_channel_monitoring": ops06_monitoring,
        "part_9_annex_d_manual_triage_and_emergency_continuity": part9_manual_triage,
        "annex_f_deployment_decision": annex_f_decision,
        "security_and_ops_controls_checklist": security_and_ops_controls_checklist,
        "external_prerequisites_and_limitations": _build_external_prerequisites_and_limitations(),
    }
    out_file.write_text(json.dumps(dossier, indent=2, ensure_ascii=False), encoding="utf-8")
    return dossier


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate Gate G3/G4 evidence dossier JSON.")
    parser.add_argument(
        "--baseline-on-time-rate",
        type=float,
        default=None,
        help="Optional real operational baseline on-time rate (e.g., 0.95). Defaults to PILOT_BASELINE_ON_TIME_RATE env or null.",
    )
    parser.add_argument(
        "--run-recovery-drill",
        action="store_true",
        help="Execute one safe OPS-07 recovery drill (restoring to a temporary directory) and record it in recovery_audit_logs.",
    )
    return parser.parse_args()


if __name__ == "__main__":
    args = _parse_args()
    res = build_gate_g3_g4_evidence_dossier(
        baseline_on_time_rate=args.baseline_on_time_rate,
        execute_recovery_drill=args.run_recovery_drill,
    )
    tech = res["gate_g3_technical_evidence"]
    g4 = res["gate_g4_ops_and_exit_evidence"]
    print(
        f"Gate G3/G4 dossier generated: CF={tech['control_fixtures_passed']}/{tech['control_fixtures_total']} | "
        f"drift_snapshots={tech['drift_monitoring']['snapshots_recorded']} | "
        f"recovery_drills={g4['recovery_drills_recorded']} | "
        f"neutral_reader_verified={g4['neutral_reader_verified']}"
    )
