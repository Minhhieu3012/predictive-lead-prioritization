"""PLPT-26 / PLPT-56 / PLPT-64 / CF-06: Shadow Batch Scoring Runner Isolated from outcome_events."""

import contextlib
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
import time
from typing import Any
import uuid

import numpy as np
import pandas as pd

from src.features.pre_t0_store import build_pre_t0_features, guard_no_outcome_join
from src.models.train_candidates import RegularizedLogisticRegressionModel, TabularPreprocessor
from src.rules.rules_engine import RULES_LABEL, build_queue

VN_TZ = timezone(timedelta(hours=7))
SHADOW_SCORING_MODE = "SHADOW_ONLY"
DEFAULT_LOCKED_SERVING_MODE = "RULES_BASELINE"
SLA_MAX_SECONDS = 900.0  # 15 phút SLA cho tối đa 5.000 bản ghi (OPS 02)


def ensure_shadow_score_table(conn: sqlite3.Connection) -> None:
    """Tạo bảng lưu vết chấm điểm ngầm (shadow_scoring_logs & alias shadow_score_logs)."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS shadow_scoring_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            enquiry_id TEXT NOT NULL,
            shadow_score REAL NOT NULL,
            model_score REAL NOT NULL,
            shadow_rank INTEGER NOT NULL DEFAULT 0,
            model_version TEXT NOT NULL,
            scoring_mode TEXT NOT NULL DEFAULT 'SHADOW_ONLY',
            serving_mode_locked TEXT NOT NULL DEFAULT 'RULES_BASELINE',
            is_visible_to_staff INTEGER NOT NULL DEFAULT 0,
            scored_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS shadow_score_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            enquiry_id TEXT NOT NULL,
            shadow_score REAL NOT NULL,
            model_version TEXT NOT NULL,
            scoring_mode TEXT NOT NULL DEFAULT 'SHADOW_ONLY',
            serving_mode_locked TEXT NOT NULL DEFAULT 'RULES_BASELINE',
            is_visible_to_staff INTEGER NOT NULL DEFAULT 0,
            scored_at TEXT NOT NULL
        )
        """
    )


def _ensure_batch_run_columns(conn: sqlite3.Connection) -> None:
    cols = {r[1] for r in conn.execute("PRAGMA table_info(batch_run_logs)").fetchall()}
    column_defs = {
        "batch_id": "TEXT",
        "records_processed": "INTEGER DEFAULT 0",
        "processed_records": "INTEGER DEFAULT 0",
        "total_records": "INTEGER DEFAULT 0",
        "failed_records": "INTEGER DEFAULT 0",
        "duration_seconds": "REAL DEFAULT 0.0",
        "sla_threshold_seconds": "REAL DEFAULT 900.0",
        "sla_limit_seconds": "REAL DEFAULT 900.0",
        "sla_met": "INTEGER DEFAULT 1",
        "model_version": "TEXT DEFAULT 'unknown'",
        "error_message": "TEXT",
        "error_detail": "TEXT",
        "created_at": "TEXT DEFAULT ''",
        "started_at": "TEXT DEFAULT ''",
        "finished_at": "TEXT DEFAULT ''",
    }
    for col_name, col_ddl in column_defs.items():
        if col_name not in cols:
            conn.execute(f"ALTER TABLE batch_run_logs ADD COLUMN {col_name} {col_ddl}")
    cols = {r[1] for r in conn.execute("PRAGMA table_info(batch_run_logs)").fetchall()}
    if "records_processed" in cols and "processed_records" in cols:
        conn.execute("UPDATE batch_run_logs SET records_processed = COALESCE(records_processed, processed_records, 0)")
        conn.execute("UPDATE batch_run_logs SET processed_records = COALESCE(processed_records, records_processed, 0)")
    if "sla_threshold_seconds" in cols and "sla_limit_seconds" in cols:
        conn.execute("UPDATE batch_run_logs SET sla_threshold_seconds = COALESCE(sla_threshold_seconds, sla_limit_seconds, 900.0)")
        conn.execute("UPDATE batch_run_logs SET sla_limit_seconds = COALESCE(sla_limit_seconds, sla_threshold_seconds, 900.0)")
    if "error_message" in cols and "error_detail" in cols:
        conn.execute("UPDATE batch_run_logs SET error_message = COALESCE(error_message, error_detail)")
        conn.execute("UPDATE batch_run_logs SET error_detail = COALESCE(error_detail, error_message)")
    if "created_at" in cols and "started_at" in cols:
        conn.execute("UPDATE batch_run_logs SET created_at = COALESCE(NULLIF(created_at, ''), started_at, '')")
        conn.execute("UPDATE batch_run_logs SET started_at = COALESCE(NULLIF(started_at, ''), created_at, '')")
    if "finished_at" in cols and "created_at" in cols:
        conn.execute("UPDATE batch_run_logs SET finished_at = COALESCE(NULLIF(finished_at, ''), created_at, '')")


def log_batch_run(
    db_path: str | Path,
    *,
    batch_id: str,
    batch_type: str = "DAILY_SHADOW_REFRESH",
    status: str = "SUCCESS",
    records_processed: int = 0,
    duration_seconds: float = 0.0,
    sla_threshold_seconds: float = SLA_MAX_SECONDS,
    model_version: str | None = None,
    error_message: str | None = None,
) -> None:
    now_iso = datetime.now(VN_TZ).replace(microsecond=0).isoformat()
    sla_met = int(duration_seconds <= sla_threshold_seconds and status == "SUCCESS")
    failed_records = 1 if status in {"FAILED", "FAILED_PARTIAL"} else 0
    ver_str = str(model_version) if model_version else "unknown"
    dur_val = round(float(duration_seconds), 4)
    sla_val = float(sla_threshold_seconds)
    rec_val = int(records_processed)

    col_values = {
        "batch_id": batch_id,
        "batch_type": batch_type,
        "status": status,
        "records_processed": rec_val,
        "total_records": rec_val,
        "processed_records": rec_val,
        "failed_records": failed_records,
        "duration_seconds": dur_val,
        "sla_threshold_seconds": sla_val,
        "sla_limit_seconds": sla_val,
        "sla_met": sla_met,
        "model_version": ver_str,
        "error_message": error_message,
        "error_detail": error_message,
        "created_at": now_iso,
        "started_at": now_iso,
        "finished_at": now_iso,
    }

    with contextlib.closing(sqlite3.connect(str(db_path))) as conn:
        with conn:
            ensure_batch_run_table(conn)
            table_cols = [r[1] for r in conn.execute("PRAGMA table_info(batch_run_logs)").fetchall()]
            insert_cols = [c for c in table_cols if c != "id" and c in col_values]
            placeholders = ", ".join("?" for _ in insert_cols)
            col_list = ", ".join(insert_cols)
            conn.execute(
                f"INSERT INTO batch_run_logs ({col_list}) VALUES ({placeholders})",
                tuple(col_values[c] for c in insert_cols),
            )
    if status in {"FAILED", "FAILED_PARTIAL"}:
        from src.security.auth import record_security_audit_log

        record_security_audit_log(
            db_path,
            event_type="BATCH_FAILURE",
            endpoint="/internal/shadow-scoring",
            status_code=500,
            detail=f"status={status}; batch_id={batch_id}; error={error_message}",
            now=datetime.fromisoformat(now_iso),
        )

def get_latest_batch_run(db_path: str | Path, batch_type: str = "DAILY_SHADOW_REFRESH") -> dict[str, Any] | None:
    p = Path(db_path)
    if not p.exists():
        return None
    with contextlib.closing(sqlite3.connect(str(p))) as conn:
        ensure_batch_run_table(conn)
        conn.row_factory = sqlite3.Row
        cur = conn.execute(
            "SELECT * FROM batch_run_logs WHERE batch_type = ? ORDER BY id DESC LIMIT 1",
            (batch_type,),
        )
        row = cur.fetchone()
        return dict(row) if row else None


def persist_shadow_scores(db_path: str | Path, shadow_df: pd.DataFrame) -> int:
    """Lưu điểm chạy ngầm vào cả `shadow_scoring_logs` và `shadow_score_logs` phục vụ giám sát."""
    if shadow_df.empty:
        return 0

    now_iso = datetime.now(VN_TZ).replace(microsecond=0).isoformat()

    with contextlib.closing(sqlite3.connect(str(db_path))) as conn:
        with conn:
            ensure_shadow_score_table(conn)

            rows_full = []
            rows_legacy = []
            for _, r in shadow_df.iterrows():
                eid = str(r["enquiry_id"])
                s_score = float(r["shadow_score"])
                m_score = float(r.get("model_score", s_score))
                s_rank = int(r.get("shadow_rank", 0))
                m_ver = str(r["model_version"])
                sc_mode = str(r.get("scoring_mode", SHADOW_SCORING_MODE))
                serv_locked = str(r.get("serving_mode_locked", DEFAULT_LOCKED_SERVING_MODE))
                sc_at = str(r.get("scored_at", now_iso))

                rows_full.append(
                    (eid, s_score, m_score, s_rank, m_ver, sc_mode, serv_locked, 0, sc_at)
                )
                rows_legacy.append(
                    (eid, s_score, m_ver, sc_mode, serv_locked, 0, sc_at)
                )

            conn.executemany(
                """
                INSERT INTO shadow_scoring_logs (
                    enquiry_id, shadow_score, model_score, shadow_rank, model_version,
                    scoring_mode, serving_mode_locked, is_visible_to_staff, scored_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                rows_full,
            )
            conn.executemany(
                """
                INSERT INTO shadow_score_logs (
                    enquiry_id, shadow_score, model_version, scoring_mode,
                    serving_mode_locked, is_visible_to_staff, scored_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                rows_legacy,
            )
            conn.commit()

    return len(rows_full)


def run_shadow_batch(
    db_path: str | Path,
    manifest_path: str | Path,
    model: RegularizedLogisticRegressionModel,
    preprocessor: TabularPreprocessor,
    *,
    requested_tables: list[str] | None = None,
    persist_logs: bool = False,
    batch_id: str | None = None,
) -> pd.DataFrame:
    """
    PLPT-64 / MOD 08 / OPS 02:
    Chạy chấm điểm ngầm (Shadow Scoring) tách biệt hoàn toàn khỏi hàng đợi phục vụ chính:
    - CHỈ được phép đọc `clean_enquiries` + `pre_t0_store` + `manifest.json`.
    - Tuyệt đối KHÔNG truy vấn `outcome_events` hoặc `raw_outcomes` (nâng LeakageError nếu cố tình).
    - Tính điểm shadow_score và thứ hạng shadow_rank không hiển thị cho Sales (is_visible_to_staff = False).
    - Đo thời lượng xử lý và ghi vết vào batch_run_logs, đảm bảo tuân thủ SLA <= 15 phút / 5.000 dòng.
    - Xử lý atomic / partial failure: Nếu có lỗi, ghi status FAILED_PARTIAL vào batch_run_logs.
    """
    bid = batch_id or f"batch-{uuid.uuid4().hex[:8]}"
    start_time = time.perf_counter()

    if requested_tables:
        for tbl in requested_tables:
            if "outcome" in tbl.lower():
                guard_no_outcome_join(["label"])

    m_path = Path(manifest_path)
    if not m_path.exists():
        raise FileNotFoundError(f"Manifest not found: {m_path}")
    manifest = json.loads(m_path.read_text(encoding="utf-8"))
    model_version = str(manifest.get("model_version", "unknown"))

    try:
        with contextlib.closing(sqlite3.connect(str(db_path))) as conn:
            with conn:
                df = pd.read_sql_query(
                    "SELECT * FROM clean_enquiries WHERE COALESCE(LOWER(TRIM(workflow_state)), '') NOT IN ('closed', 'withdrawn')",
                    conn,
                )

        empty_cols = [
            "enquiry_id",
            "shadow_score",
            "model_score",
            "shadow_rank",
            "model_version",
            "scoring_mode",
            "serving_mode_locked",
            "is_visible_to_staff",
            "scored_at",
        ]
        if df.empty:
            duration = time.perf_counter() - start_time
            if persist_logs:
                log_batch_run(
                    db_path,
                    batch_id=bid,
                    status="SUCCESS",
                    records_processed=0,
                    duration_seconds=duration,
                    model_version=model_version,
                )
            return pd.DataFrame(columns=empty_cols)

        guard_no_outcome_join(list(df.columns))
        feat_df, _ = build_pre_t0_features(df, strict_leakage=True)
        x_mat = preprocessor.transform(feat_df)
        scores = model.predict_scores(x_mat)
        now_iso = datetime.now(VN_TZ).replace(microsecond=0).isoformat()
        locked_mode = str(manifest.get("serving_mode_locked", DEFAULT_LOCKED_SERVING_MODE))

        out = pd.DataFrame(
            {
                "enquiry_id": feat_df["enquiry_id"].astype(str),
                "shadow_score": scores,
                "model_score": scores,
                "model_version": model_version,
                "scoring_mode": SHADOW_SCORING_MODE,
                "serving_mode_locked": locked_mode,
                "is_visible_to_staff": False,
                "scored_at": now_iso,
            }
        )

        # Tính thứ hạng ngầm shadow_rank (1 là điểm cao nhất)
        out = out.sort_values(by=["shadow_score", "enquiry_id"], ascending=[False, True]).reset_index(drop=True)
        out["shadow_rank"] = np.arange(1, len(out) + 1)

        if persist_logs:
            persist_shadow_scores(db_path, out)

        duration = time.perf_counter() - start_time
        if persist_logs:
            log_batch_run(
                db_path,
                batch_id=bid,
                status="SUCCESS",
                records_processed=len(out),
                duration_seconds=duration,
                model_version=model_version,
            )

        return out

    except Exception as exc:
        duration = time.perf_counter() - start_time
        if persist_logs:
            log_batch_run(
                db_path,
                batch_id=bid,
                status="FAILED_PARTIAL",
                records_processed=0,
                duration_seconds=duration,
                model_version=model_version,
                error_message=str(exc),
            )
        raise


def compute_shadow_rules_overlap(
    db_path: str | Path,
    k: int = 25,
    shadow_df: pd.DataFrame | None = None,
) -> float:
    """
    Tính tỷ lệ trùng lặp Top-K (overlap rate) giữa thứ tự Rules Baseline và thứ tự Shadow Model:
    overlap = len(set(Top_K_rules) & set(Top_K_shadow)) / min(k, len(total_eligible)).
    """
    p = Path(db_path)
    if not p.exists():
        return 0.0

    with contextlib.closing(sqlite3.connect(str(p))) as conn:
        conn.row_factory = sqlite3.Row
        cur = conn.execute(
            "SELECT * FROM clean_enquiries WHERE COALESCE(LOWER(TRIM(workflow_state)), '') NOT IN ('closed', 'withdrawn')"
        )
        enqs = [dict(r) for r in cur.fetchall()]

    if not enqs:
        return 0.0

    rules_queue = build_queue(enqs, exclude_closed=True)
    top_rules_ids = {str(x["enquiry_id"]) for x in rules_queue[:k]}

    if shadow_df is not None and not shadow_df.empty:
        s_sorted = shadow_df.sort_values(by="shadow_rank", ascending=True)
        top_shadow_ids = {str(x) for x in s_sorted["enquiry_id"].head(k)}
    else:
        with contextlib.closing(sqlite3.connect(str(p))) as conn:
            ensure_shadow_score_table(conn)
            cur = conn.execute(
                """
                SELECT enquiry_id FROM shadow_scoring_logs
                ORDER BY id DESC LIMIT 5000
                """
            )
            rows = [r[0] for r in cur.fetchall()]
        if not rows:
            return 0.0
        top_shadow_ids = set(rows[:k])

    denom = min(k, len(enqs))
    if denom == 0:
        return 0.0
    return round(len(top_rules_ids & top_shadow_ids) / denom, 4)


def get_shadow_summary(
    db_path: str | Path,
    manifest_path: str | Path | None = None,
    k: int = 25,
) -> dict[str, Any]:
    """
    Tổng hợp tóm tắt trạng thái chấm điểm ngầm theo yêu cầu Spec 09:
    GET /api/v1/shadow/summary (RBAC: MODEL_REVIEWER, ADMINISTRATOR).
    """
    p = Path(db_path)
    latest_batch = get_latest_batch_run(p)
    duration_sec = float(latest_batch["duration_seconds"]) if latest_batch else None
    sla_met = bool(latest_batch["sla_met"]) if latest_batch else True
    records_proc = int(latest_batch["records_processed"]) if latest_batch else 0

    m_ver = "unknown"
    appr_status = "SHADOW_ONLY"
    serv_mode = DEFAULT_LOCKED_SERVING_MODE

    if manifest_path and Path(manifest_path).exists():
        try:
            m = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
            m_ver = str(m.get("model_version", m_ver))
            appr_status = str(m.get("approval_status", appr_status))
            serv_mode = str(m.get("serving_mode_locked", serv_mode))
        except Exception:
            pass

    overlap = compute_shadow_rules_overlap(p, k=k)

    # Đếm số bản ghi trong shadow logs
    s_count = 0
    if p.exists():
        with contextlib.closing(sqlite3.connect(str(p))) as conn:
            ensure_shadow_score_table(conn)
            cur = conn.execute("SELECT COUNT(*) FROM shadow_scoring_logs")
            s_count = cur.fetchone()[0]

    return {
        "active_serving_mode": serv_mode,
        "fallback_reason": None if serv_mode != "FALLBACK_RULES_BASELINE" else "GATE_G1_NOT_APPROVED",
        "latest_batch_duration_sec": duration_sec,
        "sla_threshold_seconds": SLA_MAX_SECONDS,
        "sla_met": sla_met,
        "records_processed": records_proc,
        "top_k_overlap_rate": overlap,
        "registered_model_version": m_ver,
        "shadow_record_count": s_count,
        "approval_status": appr_status,
    }


# Alias hỗ trợ tên hàm rõ nghĩa shadow scoring
score_shadow_batch = run_shadow_batch



BATCH_SLA_SECONDS = 900.0  # OPS-02: <= 15 phút cho tối đa 5.000 bản ghi


def ensure_batch_run_table(conn: sqlite3.Connection) -> None:
    """PLPT-64: Tạo bảng batch_run_logs theo dõi thời lượng và trạng thái lô chạy ngầm."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS batch_run_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            batch_type TEXT NOT NULL DEFAULT 'SHADOW_SCORING',
            status TEXT NOT NULL,
            total_records INTEGER NOT NULL,
            processed_records INTEGER NOT NULL,
            failed_records INTEGER NOT NULL DEFAULT 0,
            duration_seconds REAL NOT NULL,
            sla_limit_seconds REAL NOT NULL DEFAULT 900.0,
            sla_met INTEGER NOT NULL,
            model_version TEXT NOT NULL,
            error_detail TEXT,
            started_at TEXT NOT NULL,
            finished_at TEXT NOT NULL
        )
        """
    )
    _ensure_batch_run_columns(conn)


def run_shadow_batch_with_audit(
    db_path: str | Path,
    manifest_path: str | Path,
    model: RegularizedLogisticRegressionModel,
    preprocessor: TabularPreprocessor,
    *,
    requested_tables: list[str] | None = None,
    simulate_partial_failure: bool = False,
) -> dict[str, Any]:
    """
    PLPT-64 / OPS-02: Chạy chấm điểm ngầm kèm ghi batch_run_logs (SLA <= 15p/5.000 dòng).
    Chặn tuyệt đối FAILED_PARTIAL: nếu có lỗi một phần, ghi log FAILED_PARTIAL và KHÔNG lưu điểm dở dang.
    """
    import time
    t_start = time.perf_counter()
    started_iso = datetime.now(VN_TZ).replace(microsecond=0).isoformat()
    m_path = Path(manifest_path)
    manifest = json.loads(m_path.read_text(encoding="utf-8")) if m_path.exists() else {}
    model_version = str(manifest.get("model_version", "unknown"))

    try:
        shadow_df = run_shadow_batch(
            db_path,
            manifest_path,
            model,
            preprocessor,
            requested_tables=requested_tables,
            persist_logs=False,
        )
        total_records = int(len(shadow_df))
        if simulate_partial_failure and total_records > 0:
            raise RuntimeError("FAILED_PARTIAL: Lỗi một phần lô chấm điểm ngầm, hủy ghi nhận để bảo toàn hàng đợi.")
        if total_records > 0:
            persist_shadow_scores(db_path, shadow_df)
        duration = round(time.perf_counter() - t_start, 4)
        sla_met = duration <= BATCH_SLA_SECONDS
        status = "SUCCESS"
        err_detail = None
        processed = total_records
        failed = 0
    except Exception as exc:
        duration = round(time.perf_counter() - t_start, 4)
        sla_met = duration <= BATCH_SLA_SECONDS
        status = "FAILED_PARTIAL" if "FAILED_PARTIAL" in str(exc) else "FAILED"
        err_detail = str(exc)
        total_records = 0
        processed = 0
        failed = 1
        shadow_df = pd.DataFrame()

    finished_iso = datetime.now(VN_TZ).replace(microsecond=0).isoformat()
    with contextlib.closing(sqlite3.connect(str(db_path))) as conn:
        with conn:
            ensure_batch_run_table(conn)
            conn.execute(
                """
                INSERT INTO batch_run_logs (
                    batch_type, status, total_records, processed_records, failed_records,
                    duration_seconds, sla_limit_seconds, sla_met, model_version,
                    error_detail, started_at, finished_at
                ) VALUES ('SHADOW_SCORING', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    status,
                    total_records,
                    processed,
                    failed,
                    duration,
                    BATCH_SLA_SECONDS,
                    1 if sla_met else 0,
                    model_version,
                    err_detail,
                    started_iso,
                    finished_iso,
                ),
            )
            conn.commit()

    if status in {"FAILED", "FAILED_PARTIAL"}:
        from src.security.auth import record_security_audit_log

        record_security_audit_log(
            db_path,
            event_type="BATCH_FAILURE",
            endpoint="/internal/shadow-scoring",
            status_code=500,
            detail=f"status={status}; model_version={model_version}; error={err_detail}",
            now=datetime.fromisoformat(finished_iso),
        )

    return {
        "status": status,
        "total_records": total_records,
        "processed_records": processed,
        "failed_records": failed,
        "duration_seconds": duration,
        "sla_limit_seconds": BATCH_SLA_SECONDS,
        "sla_met": sla_met,
        "model_version": model_version,
        "error_detail": err_detail,
        "scores_persisted": status == "SUCCESS" and total_records > 0,
    }
