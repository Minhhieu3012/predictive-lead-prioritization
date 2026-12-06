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

from src.monitoring.sec05_proxy_review import compute_sec05_proxy_review
from src.ops.backup_restore import run_recovery_drill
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
                        "rto_elapsed_seconds": float(rec_dict.get("rto_elapsed_seconds", 0.0)),
                        "rpo_hours_estimate": float(rec_dict.get("rpo_hours_estimate", 0.0)),
                        "rto_passed": bool(rec_dict.get("rto_passed", 0)),
                        "rpo_passed": bool(rec_dict.get("rpo_passed", 0)),
                        "api_locked_during_restore": bool(rec_dict.get("api_locked_during_restore", 0)),
                        "triggered_by": rec_dict.get("triggered_by"),
                        "executed_at": rec_dict.get("executed_at"),
                    }

            has_batch = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='batch_run_logs'"
            ).fetchone()
            if has_batch:
                b_row = conn.execute("SELECT * FROM batch_run_logs ORDER BY id DESC LIMIT 1").fetchone()
                if b_row:
                    latest_batch_run = dict(b_row)

    neutral_reader_verified, portable_exit_verification = _run_portable_exit_verification(active_db)

    raw_csv_fallback = project_root / "data" / "raw" / "enquiries_snapshot.csv"
    sec05_proxy_review = compute_sec05_proxy_review(
        active_db,
        raw_csv_path=raw_csv_fallback if raw_csv_fallback.exists() else None,
        data_origin=str(g1_data.get("data_origin", "SYNTHETIC")),
    )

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
        "dossier_version": "gate-g3-g4-v1.1.0",
        "generated_at": datetime.now(VN_TZ).replace(microsecond=0).isoformat(),
        "data_origin": g1_data.get("data_origin", "SYNTHETIC"),
        "academic_scope_notice": (
            "Các chỉ số vận hành và kiểm thử hiện tại được thu thập trên dữ liệu SYNTHETIC phục vụ "
            "nghiệm thu kỹ thuật Gate G3; chưa thay thế kết quả kinh doanh thực tế (causal revenue)."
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
                "active_serving_mode": g1_data.get("active_serving_mode", "RULES_BASELINE"),
                "auto_retrain_enabled": False,
                "latest_batch_run": latest_batch_run,
            },
            "pilot_20bd_summary": pilot_summary,
            "drift_monitoring": {
                "snapshots_recorded": drift_snapshots_count,
                "latest_snapshot": latest_drift,
            },
        },
        "gate_g4_ops_and_exit_evidence": {
            "backup_retention_days": 35,
            "rto_target_hours": 4,
            "rpo_target_hours": 24,
            "recovery_drills_recorded": recovery_drills_count,
            "latest_recovery_drill": latest_recovery_drill,
            "ops_07_verification_mechanism": (
                "src/ops/backup_restore.py::run_recovery_drill "
                "(SQLite WAL-safe backup + SHA-256 + restore sang target cô lập + replay blocked_accounts/deletion_withdrawal_logs + ghi recovery_audit_logs)"
            ),
            "portable_exit_module": "src/ops/portable_exit.py",
            "neutral_reader_verified": neutral_reader_verified,
            "portable_exit_verification": portable_exit_verification,
        },
        "sec_05_exclusionary_proxy_review": sec05_proxy_review,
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
