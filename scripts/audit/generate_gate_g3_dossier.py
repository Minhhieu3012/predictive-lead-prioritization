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
    """Điểm 5b & Sprint 5 Điểm 4 (Part 9 / Annex D): Phân loại thủ công, dịch vụ khẩn cấp & báo cáo gián đoạn đầu-cuối."""
    return {
        "standard": "Part 9 & Annex D (Manual Triage Fallback, Emergency Continuity & End-to-End Disruption Reporting)",
        "ai_is_non_blocking_decision_support": True,
        "end_to_end_provider_disruption_reporting_required": True,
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
        "end_to_end_provider_disruption_reporting_procedure": (
            "Ghi nhận và báo cáo gián đoạn nhà cung cấp đầu-cuối (Report end-to-end provider disruption) "
            "từ hạ tầng/Cloud/mạng tới tầng ứng dụng (mốc bắt đầu, phạm vi ảnh hưởng, mốc khôi phục, "
            "nguyên nhân gốc), gửi tới Purchaser Sponsor và Privacy & Security Owners, song song duy trì "
            "liên tục quy trình phân loại thủ công và dịch vụ khẩn cấp."
        ),
        "disruption_report_recipients": [
            "Purchaser Sponsor (SongNhat)",
            "Privacy & Security Owners (SongNhat)",
        ],
        "post_recovery_reconciliation_required": True,
        "references": [
            "docs/handover/operations_runbook.md",
            "docs/handover/user_guide_5_roles.md",
        ],
    }


def _build_proprietary_dependencies_and_exit_alternatives() -> dict[str, Any]:
    """Sprint 5 Điểm 1 (Part 6 / DEL 06 / OPS 08): Công bố 0 phụ thuộc độc quyền lõi & phương án thay thế khi thoát."""
    return {
        "standard": "Part 6 & DEL 06 / OPS 08 (Proprietary Dependencies & Exit Alternatives)",
        "proprietary_core_dependencies_count": 0,
        "proprietary_core_dependencies": [],
        "open_source_core_stack": [
            {
                "component": "Python",
                "license": "PSF",
                "license_cost_vnd": 0,
                "role": "Ngôn ngữ thực thi lõi pipeline, API và kiểm toán",
            },
            {
                "component": "FastAPI",
                "license": "MIT",
                "license_cost_vnd": 0,
                "role": "Khung REST API cho Workspace & kiểm soát RBAC",
            },
            {
                "component": "Uvicorn",
                "license": "BSD-3",
                "license_cost_vnd": 0,
                "role": "ASGI server thuần CPU phục vụ ứng dụng web",
            },
            {
                "component": "Pandas",
                "license": "BSD-3",
                "license_cost_vnd": 0,
                "role": "Xử lý dữ liệu bảng, đối soát CSV và phân tích phân khúc",
            },
            {
                "component": "NumPy",
                "license": "BSD-3",
                "license_cost_vnd": 0,
                "role": "Tính toán số học cho Rules Engine, tiền xử lý và đánh giá",
            },
            {
                "component": "SciPy",
                "license": "BSD-3",
                "license_cost_vnd": 0,
                "role": "Tối ưu hóa mô hình tuyến tính chuẩn tắc và kiểm định thống kê",
            },
            {
                "component": "HTTPX",
                "license": "BSD-3",
                "license_cost_vnd": 0,
                "role": "HTTP client chuẩn phục vụ kiểm thử tích hợp API",
            },
            {
                "component": "Pytest",
                "license": "MIT",
                "license_cost_vnd": 0,
                "role": "Khung kiểm thử tự động và 40 Control Fixtures",
            },
            {
                "component": "SQLite",
                "license": "Public Domain",
                "license_cost_vnd": 0,
                "role": "Cơ sở dữ liệu WAL-safe single-tenant và sao lưu xoay vòng",
            },
            {
                "component": "Vanilla HTML/CSS/JS Frontend",
                "license": "Open Web Standards (0 VND)",
                "license_cost_vnd": 0,
                "role": "Giao diện Workspace 3 tab không lệ thuộc framework độc quyền",
            },
        ],
        "external_non_core_dependencies": [
            {
                "dependency": "Vietnam Cloud Infrastructure Hosting (Linux VM / Compute / SSD Storage / Managed Backup VN)",
                "scope": "OUTSIDE_CORE",
                "exit_alternative": (
                    "Di chuyển nguyên trạng sang bất kỳ Linux VM Cloud VN hoặc máy chủ vật lý on-premise nào "
                    "tại Việt Nam (Viettel IDC, VNPT Cloud, FPT Cloud, CMC Cloud hoặc phòng máy nội bộ SongNhat) "
                    "bằng Python >= 3.11 và gói thoát trung lập UTF-8 CSV/JSON."
                ),
            },
            {
                "dependency": "Local SQLite Operational Store (when scaling or switching RDBMS)",
                "scope": "OUTSIDE_CORE",
                "exit_alternative": (
                    "Chuyển đổi trực tiếp từ SQLite sang PostgreSQL, MySQL/MariaDB hoặc SQL Server bằng "
                    "schema.sql, schema_ddl.json và 9 tệp UTF-8 CSV kèm mã băm SHA-256 trong gói thoát "
                    "(export_portable_exit_bundle / verify_bundle_with_neutral_reader)."
                ),
            },
            {
                "dependency": "Source CRM / ERP Exporting Daily CSV (enquiries_snapshot.csv & outcome_events.csv)",
                "scope": "OUTSIDE_CORE",
                "exit_alternative": (
                    "Tích hợp lỏng qua hợp đồng 2 tệp UTF-8 CSV chuẩn; giữ nguyên CRM hiện hữu hoặc thay bằng "
                    "bất kỳ CRM nội địa/quốc tế nào mà không cần sửa mã nguồn lõi, đồng thời nhập ngược được "
                    "clean_enquiries.csv, merge_audit_log.csv và blocked_accounts.csv."
                ),
            },
            {
                "dependency": "Custom Predictive ML Candidate Artifacts (if enabled after Gate G1)",
                "scope": "OUTSIDE_CORE",
                "exit_alternative": (
                    "Thay thế tức thời bằng RULES_BASELINE (POST /api/v1/shadow/fallback hoặc triển khai 4 luật "
                    "tường minh từ rules_and_model_manifest.json) hoặc cấu hình hàng đợi trực tiếp trên CRM "
                    "nội địa mà không bị khóa chặt nhà cung cấp."
                ),
            },
            {
                "dependency": "Operational Workstations, Reverse Proxy & TLS Certificates",
                "scope": "OUTSIDE_CORE",
                "exit_alternative": (
                    "Thay thế tự do bằng bất kỳ reverse proxy mã nguồn mở nào (Nginx, Caddy, HAProxy) và chứng chỉ "
                    "TLS X.509/ACME chuẩn; người dùng truy cập qua trình duyệt tiêu chuẩn, không cần client độc quyền."
                ),
            },
        ],
        "reference": "docs/handover/portable_exit_guide.md",
    }


def _build_del05_workload_pricing_and_overage_controls() -> dict[str, Any]:
    """Sprint 5 Điểm 3 (Part 11 & Part 12 / DEL 05): 7 đơn vị khối lượng, Expected vs Max, duyệt vượt mức & 5 hạng mục Purchaser hours."""
    return {
        "standard": "Part 11 & Part 12 / DEL 05 (Workload Unit Pricing, Expected vs. Max, Overage Controls & Purchaser Hours)",
        "max_monthly_row_evaluations": 200000,
        "expected_monthly_row_evaluations": {
            "min": 11000,
            "max": 35000,
            "assumed_active_enquiries_per_month": 500,
            "note": "Dự kiến ~11.000-35.000 lượt đánh giá/tháng cho ~500 hồ sơ hoạt động (đánh giá hằng ngày + shadow/rerun).",
        },
        "external_llm_token_cost_vnd": 0,
        "require_written_approval_before_overage": True,
        "overage_approval_owner": "Purchaser Sponsor (SongNhat)",
        "overage_control_notice": (
            "Mọi khối lượng vượt trần tối đa 200.000 lượt đánh giá/tháng hoặc phát sinh hạng mục ngoài định phí "
            "bắt buộc phải có phê duyệt trước bằng văn bản của Purchaser Sponsor (require written approval before overage)."
        ),
        "priced_workload_units": {
            "row_evaluation": {
                "unit_id": "row_evaluation",
                "label_vi": "Mỗi lượt đánh giá dòng (Row evaluation)",
                "expected_monthly_volume": "11.000 - 35.000 lượt/tháng",
                "max_included_volume": "200.000 lượt/tháng",
                "pricing_basis": "Bao gồm trong định phí VM thuần CPU tại VN (0 VND chi phí token LLM)",
                "overage_policy": "Bắt buộc phê duyệt bằng văn bản trước khi vượt trần 200.000 lượt/tháng",
            },
            "rerun": {
                "unit_id": "rerun",
                "label_vi": "Chạy lại lô chấm điểm (Rerun)",
                "expected_monthly_volume": "2 - 5 lần chạy lại/tháng",
                "max_included_volume": "Tính gộp trong trần 200.000 lượt/tháng (<= 5.000 hồ sơ/lô)",
                "pricing_basis": "Bao gồm trong định phí VM thuần CPU",
                "overage_policy": "Bắt buộc phê duyệt bằng văn bản nếu tổng lượt vượt trần tháng",
            },
            "failed_import": {
                "unit_id": "failed_import",
                "label_vi": "Nạp lỗi / Cách ly Quarantine (Failed import)",
                "expected_monthly_volume": "1 - 5 đợt xử lý dòng lỗi/tháng",
                "max_included_volume": "Cách ly Quarantine tự động trong trần lưu lượng tháng",
                "pricing_basis": "0 VND phụ phí kỹ thuật CPU; công đối soát thuộc giờ Data Steward",
                "overage_policy": "Bắt buộc phê duyệt bằng văn bản nếu yêu cầu dịch vụ làm sạch dữ liệu ngoài phạm vi",
            },
            "storage": {
                "unit_id": "storage",
                "label_vi": "Lưu trữ cơ sở dữ liệu & Backup 35 ngày (Storage)",
                "expected_monthly_volume": "1 - 5 GB (CSDL SQLite WAL, audit logs, 35 bản sao lưu xoay vòng)",
                "max_included_volume": "50 GB SSD + sao lưu xoay vòng 35 ngày tại VN",
                "pricing_basis": "Bao gồm trong định phí hạ tầng Cloud VN (1,0-3,0tr VND/tháng)",
                "overage_policy": "Cảnh báo tại 80% (40 GB); bắt buộc phê duyệt bằng văn bản trước khi mở rộng > 50 GB",
            },
            "initial_training": {
                "unit_id": "initial_training",
                "label_vi": "Huấn luyện mô hình ban đầu (Initial training)",
                "expected_monthly_volume": "0 lần (Rules-Only) hoặc 1 lần duy nhất tại Gate G1 (Predictive ML Nhánh 3)",
                "max_included_volume": "1 chu kỳ huấn luyện & kiểm định Gate G1 hoàn chỉnh",
                "pricing_basis": "Tách dòng cố định trong gói Predictive ML (Annex E); 0 VND ở tuyến Rules-Only; 0 VND GPU/LLM",
                "overage_policy": "Bắt buộc phê duyệt bằng văn bản nếu mở rộng phân khúc hoặc mô hình ngoài phạm vi",
            },
            "permitted_retraining": {
                "unit_id": "permitted_retraining",
                "label_vi": "Huấn luyện lại được phép (Permitted retraining)",
                "expected_monthly_volume": "0 lần/năm (Rules) hoặc 1 - 2 lần/năm (Predictive ML sau đủ nhãn chín 60 ngày)",
                "max_included_volume": "Tối đa 2 chu kỳ/năm theo khuyến nghị Model Reviewer & phê duyệt văn bản (auto_retrain_enabled = false)",
                "pricing_basis": "0 VND phí bản quyền/CPU chạy nội bộ (0 VND GPU/LLM); tách đơn đặt hàng riêng có trần nếu thuê tái thẩm định",
                "overage_policy": "Bắt buộc phê duyệt bằng văn bản của Purchaser Sponsor & Model Reviewer trước mọi lần retrain",
            },
            "export": {
                "unit_id": "export",
                "label_vi": "Xuất dữ liệu kiểm toán & Gói thoát trung lập (Export)",
                "expected_monthly_volume": "1 - 4 lượt/tháng (audit logs, diễn tập) + 1 gói thoát đầy đủ khi bàn giao/rời hệ thống",
                "max_included_volume": "Không giới hạn lượt xuất tự phục vụ UTF-8 CSV/JSON chuẩn",
                "pricing_basis": "0 VND phí xuất dữ liệu & phí thoát (Part 6, DEL 04, OPS 08)",
                "overage_policy": "Bắt buộc phê duyệt bằng văn bản nếu phát sinh đầu nối xuất định dạng độc quyền ngoài chuẩn",
            },
        },
        "purchaser_hours_categories": {
            "data_reconstruction": {
                "category_id": "data_reconstruction",
                "label_vi": "Tái tạo dữ liệu (Data reconstruction)",
                "owners": ["Data Steward", "Sales Owner"],
                "rules_only_hours": 12,
                "predictive_ml_hours": 24,
                "expanded_reserve_hours": "24 - 36 giờ",
                "rules_only_track": "12 giờ ban đầu (trong tổng 40h Annex E)",
                "predictive_ml_track": "24 giờ ban đầu (trong tổng 80h Annex E; dự phòng 24-36h trong del_01_go_addendum.md)",
            },
            "outcome_audit": {
                "category_id": "outcome_audit",
                "label_vi": "Kiểm toán kết quả (Outcome audit)",
                "owners": ["Sales Owner", "Model Reviewer", "Privacy & Security Owners"],
                "rules_only_hours": 8,
                "predictive_ml_hours": 18,
                "expanded_reserve_hours": "24 - 36 giờ",
                "rules_only_track": "8 giờ ban đầu (trong tổng 40h Annex E)",
                "predictive_ml_track": "18 giờ ban đầu (trong tổng 80h Annex E; dự phòng 24-36h)",
            },
            "labeling": {
                "category_id": "labeling",
                "label_vi": "Gán nhãn & Đối soát Rubric (Labeling)",
                "owners": ["Data Steward", "Sales Owner"],
                "rules_only_hours": 6,
                "predictive_ml_hours": 20,
                "expanded_reserve_hours": "24 - 36 giờ",
                "rules_only_track": "6 giờ ban đầu (trong tổng 40h Annex E)",
                "predictive_ml_track": "20 giờ ban đầu (trong tổng 80h Annex E; dự phòng 24-36h)",
            },
            "training": {
                "category_id": "training",
                "label_vi": "Đào tạo người dùng (Training)",
                "owners": ["Sales Owner", "Administrator", "Privacy & Security Owners"],
                "rules_only_hours": 14,
                "predictive_ml_hours": 18,
                "expanded_reserve_hours": "28 - 42 giờ",
                "rules_only_track": "14 giờ ban đầu (trong tổng 40h Annex E)",
                "predictive_ml_track": "18 giờ ban đầu (trong tổng 80h Annex E; dự phòng 28-42h)",
            },
            "monthly_review": {
                "category_id": "monthly_review",
                "label_vi": "Rà soát hằng tháng (Monthly review)",
                "owners": [
                    "Data Steward",
                    "Sales Owner",
                    "Model Reviewer",
                    "Privacy & Security Owners",
                    "Purchaser Sponsor",
                ],
                "rules_only_hours_per_month": 4,
                "predictive_ml_hours_per_month": 8,
                "expanded_reserve_hours_per_month": "4 - 12 giờ / tháng",
                "rules_only_track": "4 giờ/tháng (144h / 36 tháng = 21,6tr VND theo Annex E)",
                "predictive_ml_track": "8 giờ/tháng (288h / 36 tháng = 43,2tr VND theo Annex E)",
            },
        },
        "purchaser_hours_totals": {
            "rules_only_annex_e": "40h ban đầu (12+8+6+14) + 4h/tháng = 184h / 3 năm",
            "predictive_ml_annex_e": "80h ban đầu (24+18+20+18) + 8h/tháng = 368h / 3 năm",
            "expanded_12w_reserve_del01": "100-150h trong 12 tuần triển khai + 4-12h/tháng",
        },
        "reference": "docs/handover/del05_del06_tco_sla_and_deletion_checklist.md",
    }


def _build_unresolved_outcome_maturity(
    active_db: Path,
    *,
    data_origin: str,
) -> dict[str, Any]:
    """Sprint 5 Điểm 5a (Gate G3 / Part 10 / DAT 04): Đọc động số hồ sơ Unknown/chưa chín từ SQLite."""
    total_enquiries = 0
    mature_known_count = 0
    unresolved_unknown_count = 0
    open_24h_unresolved_count = 0
    cohort_breakdown: dict[str, dict[str, int]] = {}

    if active_db.exists():
        with contextlib.closing(sqlite3.connect(str(active_db))) as conn:
            tables = {
                row[0]
                for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
            if "clean_enquiries" in tables:
                clean_cols = {
                    row[1] for row in conn.execute("PRAGMA table_info(clean_enquiries)").fetchall()
                }
                has_cohort_col = "cohort" in clean_cols
                cohort_expr = "COALESCE(NULLIF(TRIM(e.cohort), ''), 'UNSPECIFIED')" if has_cohort_col else "'UNSPECIFIED'"

                outcome_table: str | None = None
                if "raw_outcomes" in tables:
                    outcome_table = "raw_outcomes"
                elif "outcome_events" in tables:
                    outcome_table = "outcome_events"

                if outcome_table is not None:
                    out_cols = {
                        row[1] for row in conn.execute(f"PRAGMA table_info({outcome_table})").fetchall()
                    }
                    label_expr = "UPPER(TRIM(COALESCE(o.label, '')))" if "label" in out_cols else "''"
                    mat_expr = "UPPER(TRIM(COALESCE(o.maturity_state, '')))" if "maturity_state" in out_cols else "''"
                    rows = conn.execute(
                        f"""
                        WITH latest_outcomes AS (
                            SELECT o1.*
                            FROM {outcome_table} o1
                            INNER JOIN (
                                SELECT enquiry_id, MAX(rowid) AS max_rowid
                                FROM {outcome_table}
                                GROUP BY enquiry_id
                            ) latest
                              ON o1.enquiry_id = latest.enquiry_id
                             AND o1.rowid = latest.max_rowid
                        )
                        SELECT {cohort_expr} AS cohort_name,
                               {label_expr} AS label_norm,
                               {mat_expr} AS mat_norm,
                               COUNT(*) AS cnt
                        FROM clean_enquiries e
                        LEFT JOIN latest_outcomes o
                          ON TRIM(CAST(e.enquiry_id AS TEXT)) = TRIM(CAST(o.enquiry_id AS TEXT))
                        GROUP BY cohort_name, label_norm, mat_norm
                        """
                    ).fetchall()
                else:
                    rows = conn.execute(
                        f"""
                        SELECT {cohort_expr} AS cohort_name,
                               '' AS label_norm,
                               '' AS mat_norm,
                               COUNT(*) AS cnt
                        FROM clean_enquiries e
                        GROUP BY cohort_name
                        """
                    ).fetchall()

                for cohort_name, label_norm, mat_norm, cnt in rows:
                    c_name = str(cohort_name)
                    c_cnt = int(cnt)
                    total_enquiries += c_cnt
                    is_mature_known = (label_norm in {"POSITIVE", "NEGATIVE"}) and (
                        mat_norm in {"MATURE", ""}
                    )
                    bucket = cohort_breakdown.setdefault(
                        c_name,
                        {"total": 0, "mature_known": 0, "unresolved_unknown": 0},
                    )
                    bucket["total"] += c_cnt
                    if is_mature_known:
                        mature_known_count += c_cnt
                        bucket["mature_known"] += c_cnt
                    else:
                        unresolved_unknown_count += c_cnt
                        bucket["unresolved_unknown"] += c_cnt
                        if c_name.upper() == "OPEN_24H":
                            open_24h_unresolved_count += c_cnt

    unresolved_pct = (
        round(unresolved_unknown_count / total_enquiries * 100.0, 2)
        if total_enquiries > 0
        else 0.0
    )
    is_real_data = str(data_origin).strip().upper() == "REAL"
    # Ngay cả khi có DB synthetic, kết quả Pilot thực tế chưa đủ 60 ngày dương lịch vẫn là False
    pilot_real_outcomes_mature_60d = False if not is_real_data else (
        total_enquiries > 0 and unresolved_unknown_count == 0
    )

    return {
        "standard": "Gate G3 / Part 10 / DAT 04 (Unresolved Outcome Maturity Record)",
        "status": "DEFERRED_UNTIL_60D_MATURITY",
        "data_origin": str(data_origin).strip().upper(),
        "calendar_maturity_window_days": 60,
        "pilot_real_outcomes_mature_60d": pilot_real_outcomes_mature_60d,
        "real_pilot_outcomes_unresolved_pct": 100.0 if not pilot_real_outcomes_mature_60d else 0.0,
        "total_enquiries_in_db": total_enquiries,
        "mature_known_outcomes_count": mature_known_count,
        "unresolved_unknown_outcomes_count": unresolved_unknown_count,
        "unresolved_unknown_outcomes_pct": unresolved_pct,
        "open_24h_unresolved_count": open_24h_unresolved_count,
        "cohort_maturity_breakdown": cohort_breakdown,
        "prohibit_forcing_unknown_to_negative": True,
        "followup_plan_reference": "docs/governance/60_day_outcome_followup_plan.md",
        "summary_note": (
            f"Ghi nhận tại Gate G3: hiện có {unresolved_unknown_count}/{total_enquiries} hồ sơ "
            f"({unresolved_pct}%, trong đó {open_24h_unresolved_count} hồ sơ thuộc OPEN_24H) ở trạng thái "
            "Unknown/IMMATURE chưa đủ 60 ngày dương lịch; đồng thời 100% kết quả Pilot vận hành thực tế "
            "đang ở trạng thái DEFERRED_UNTIL_60D_MATURITY (pilot_real_outcomes_mature_60d = false) do "
            "dữ liệu hiện hành là SYNTHETIC và lịch trình nén trước hạn 60 ngày theo docs/governance/60_day_outcome_followup_plan.md."
        ),
    }


def _build_annex_c_retention_approval() -> dict[str, Any]:
    """Sprint 5 Điểm 5b (Annex C): Lịch lưu trữ đề xuất 4 mốc (không phải luật định) chờ Legal & Records Owners duyệt."""
    raw_days = int(ANNEX_C_RETENTION_POLICY.get("raw_exports_retention_days", 30))
    audit_months = int(ANNEX_C_RETENTION_POLICY.get("audit_and_queue_logs_retention_months", 12))
    backup_days = int(ANNEX_C_RETENTION_POLICY.get("backup_rotation_days", BACKUP_RETENTION_DAYS))
    return {
        "standard": "Annex C & SEC 04 (Proposed Operational Retention Schedule)",
        "proposed_operational_limits_not_statutory": True,
        "legal_and_records_owner_approval_status": "PENDING_OFFICIAL_APPROVAL_BEFORE_REAL_DATA",
        "approval_owners": [
            "SongNhat Legal Owner",
            "SongNhat Records Owner",
            "Privacy & Security Owners (SongNhat)",
        ],
        "proposed_schedule": {
            "raw_staging_exports": {
                "duration": f"{raw_days}d",
                "days": raw_days,
                "label_vi": f"{raw_days} ngày — dữ liệu staging / bản xuất thô (raw staging & raw exports)",
                "source_policy_key": "raw_exports_retention_days",
            },
            "queue_and_audit_logs": {
                "duration": f"{audit_months}m",
                "months": audit_months,
                "label_vi": f"{audit_months} tháng — nhật ký hàng đợi & kiểm toán (queue & audit logs)",
                "source_policy_key": "audit_and_queue_logs_retention_months",
            },
            "enquiry_decision_snapshots": {
                "duration": "24m",
                "months": 24,
                "label_vi": "24 tháng — ảnh chụp quyết định hồ sơ (enquiry decision snapshots)",
                "source_policy_key": "enquiry_decision_snapshots",
            },
            "rolling_backups": {
                "duration": f"{backup_days}d",
                "days": backup_days,
                "label_vi": f"{backup_days} ngày — bản sao lưu xoay vòng SQLite WAL-safe (rolling backups)",
                "source_policy_key": "backup_rotation_days",
            },
        },
        "source_policy_constant": "src/ops/backup_restore.py::ANNEX_C_RETENTION_POLICY",
        "approval_notice": (
            "Các mốc 30 ngày / 12 tháng / 24 tháng / 35 ngày là mốc vận hành đề xuất "
            "(proposed operational limits, not statutory retention periods) — "
            "CHỜ LEGAL & RECORDS OWNERS SONGNHAT PHÊ DUYỆT CHÍNH THỨC TRƯỚC DỮ LIỆU THẬT."
        ),
        "references": [
            "docs/governance/pilot_evidence_and_gate_g3_g4_dossier.md",
            "docs/handover/del05_del06_tco_sla_and_deletion_checklist.md",
            "docs/governance/vietnam_compliance_and_subprocessor_dossier.md",
        ],
    }


def _build_annex_f_deployment_decision(active_serving_mode: str) -> dict[str, Any]:
    """Điểm 6 & Sprint 5 Điểm 2 (SEC 01 / OPS 03 / SEC 07 / Annex C / Annex F): Hồ sơ Quyết định Triển khai."""
    rights_workflow = {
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
    }
    trained_model_controls = {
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
    }
    artifact_correction_decision_matrix = {
        "IMMEDIATE_SERVING_SUPPRESSION": {
            "level": 1,
            "decision_code": "IMMEDIATE_SERVING_SUPPRESSION",
            "annex_c_action": "Immediate Serving Suppression",
            "trigger_criteria": (
                "Yêu cầu xóa/rút đồng ý hoặc hạn chế đơn lẻ tác động < 5% mẫu huấn luyện của phân khúc "
                "và vẫn duy trì độ phủ nhãn >= 90%."
            ),
            "required_action": (
                "Ghi blocked_accounts & deletion_withdrawal_logs, xóa trên raw_enquiries/clean_enquiries, "
                "chặn lập tức ở tầng phục vụ/chấm điểm và replay bắt buộc khi khôi phục backup 35 ngày."
            ),
            "auto_retrain_enabled": False,
            "decision_owners": ["SUPERVISOR", "DATA_STEWARD", "ADMINISTRATOR"],
        },
        "RESTRICT_ARTIFACT_SEGMENT": {
            "level": 2,
            "decision_code": "RESTRICT_ARTIFACT_SEGMENT",
            "annex_c_action": "Restricting an Artifact",
            "trigger_criteria": (
                "Lệnh xóa/hiệu chỉnh tập trung vào một phân khúc cụ thể hoặc làm giảm độ phủ nhãn/đặc trưng "
                "của phân khúc xuống < 90%."
            ),
            "required_action": (
                "Hạn chế sử dụng tạo tác mô hình (Restricting an Artifact) — khóa phân khúc chịu ảnh hưởng "
                "quay về phục vụ bằng RULES_BASELINE cho đến khi dữ liệu sạch đạt chuẩn và được Model Reviewer duyệt lại."
            ),
            "auto_retrain_enabled": False,
            "decision_owners": ["MODEL_REVIEWER", "DATA_STEWARD", "ADMINISTRATOR"],
        },
        "GOVERNED_MANUAL_RETRAIN_OR_RETIRE_MODEL": {
            "level": 3,
            "decision_code": "GOVERNED_MANUAL_RETRAIN_OR_RETIRE_MODEL",
            "annex_c_action": "Governed Manual Retraining or Retiring a Model",
            "trigger_criteria": (
                "Khối lượng xóa/hiệu chỉnh vượt ngưỡng trọng yếu >= 5% tập huấn luyện, làm suy giảm "
                "chất lượng dưới ngưỡng Gate G1, hoặc có chỉ thị pháp lý bằng văn bản từ Data Controller."
            ),
            "required_action": (
                "Khóa ngay về FALLBACK_RULES_BASELINE (POST /api/v1/shadow/fallback) và tiến hành: "
                "(a) Huấn luyện lại thủ công có duyệt (Governed Manual Retraining) trên tập dữ liệu sạch "
                "kèm tái duyệt đầy đủ Gate G1, HOẶC (b) Thu hồi/loại bỏ mô hình (Retiring a Model). "
                "Tuyệt đối giữ auto_retrain_enabled = false."
            ),
            "auto_retrain_enabled": False,
            "decision_owners": ["MODEL_REVIEWER", "ADMINISTRATOR", "SONGNAT_DATA_CONTROLLER"],
        },
    }

    return {
        "standard": "Annex F — Deployment Decision Record (SEC 01, OPS 03, SEC 07, OPS 06, Annex C)",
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
        "sec_07_rights_handling_workflow": rights_workflow,
        "trained_model_impact_controls": trained_model_controls,
        "sec_07_rights_handling_and_trained_model_impact": {
            "rights_handling_workflow": rights_workflow,
            "trained_model_impact_controls": trained_model_controls,
            "artifact_correction_decision_matrix": artifact_correction_decision_matrix,
            "reference": "docs/handover/del05_del06_tco_sla_and_deletion_checklist.md",
        },
        "references": [
            "docs/governance/pilot_evidence_and_gate_g3_g4_dossier.md",
            "docs/governance/vietnam_compliance_and_subprocessor_dossier.md",
            "docs/governance/rfp_requirement_compliance_matrix.md",
            "docs/handover/del05_del06_tco_sla_and_deletion_checklist.md",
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
    proprietary_exit_info = _build_proprietary_dependencies_and_exit_alternatives()
    del05_workload_controls = _build_del05_workload_pricing_and_overage_controls()
    unresolved_outcome_maturity = _build_unresolved_outcome_maturity(
        active_db, data_origin=data_origin
    )
    annex_c_retention_approval = _build_annex_c_retention_approval()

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
        "dossier_version": "gate-g3-g4-v1.3.0",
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
            "unresolved_outcome_maturity": unresolved_outcome_maturity,
            "drift_monitoring": {
                "snapshots_recorded": drift_snapshots_count,
                "latest_snapshot": latest_drift,
            },
        },
        "pilot_evidence_classification": pilot_evidence_classification,
        "unresolved_outcome_maturity": unresolved_outcome_maturity,
        "annex_c_retention_approval": annex_c_retention_approval,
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
        "proprietary_dependencies_and_exit_alternatives": proprietary_exit_info,
        "del_05_workload_pricing_and_overage_controls": del05_workload_controls,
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
